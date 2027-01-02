/// What each lever promised and what came of it. Python:
/// `tokens_api/levers.py`.
library;

import 'dart:math';

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/overview.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

const int _days = 7;

/// The metrics that the days of the store give, from the sums of a week: usd,
/// calls, sub, opus, over, home.
final Map<String, double? Function(List<double> sums)> _metrics = {
  'usd_per_day': (sums) => sums[0] / _days,
  'calls_per_day': (sums) => sums[1] / _days,
  'usd_per_call': (sums) => ratio(sums[0], sums[1]),
  'subagent_usd_share': (sums) => ratio(sums[2], sums[0]),
  'opus_usd_share': (sums) => ratio(sums[3], sums[0]),
  'over_budget_usd_share': (sums) => ratio(sums[4], sums[0]),
  'home_cwd_usd_share': (sums) => ratio(sums[5], sums[0]),
};

List<Json> _rolling(List<List<Object?>> rows, String metric) {
  final of = _metrics[metric];
  if (of == null) return const [];
  return [
    for (var at = 0; at < rows.length; at++)
      {
        'date': rows[at].first,
        'value': of([
          for (var column = 1; column < rows[at].length; column++)
            pythonSum([
              for (var day = max(0, at - _days + 1); day <= at; day++)
                (rows[day][column]! as num).toDouble(),
            ]),
        ]),
      },
  ];
}

/// The panel; [home] is the folder of the user.
Json levers(Database db, Filters filters, String home) {
  final rows = [
    for (final row in db.select(
      'SELECT source, date, lever, metric, baseline, predicted, actual,'
      ' lower_is_better, status, outcome, detail FROM levers',
    ))
      Json.of(row),
  ];
  final always = Filters(
    since: 0,
    until: filters.until,
    cwd: filters.cwd,
    model: filters.model,
    scope: filters.scope,
    query: filters.query,
  );
  final daily = dailyRows(db, always, home);
  final snapshots = [
    for (final row in db.select(
      'SELECT name, metrics FROM snapshots ORDER BY name',
    ))
      (
        day: firstOf(row.columnAt(0) as String, 10),
        metrics: pythonJsonDecode(textOr(row.columnAt(1), '{}'))! as Json,
      ),
  ];
  final metrics = {
    for (final row in rows)
      if (row['metric'] case final String metric when metric.isNotEmpty) metric,
  }.toList()..sort(compareByCodePoint);
  return {
    'rows': rows,
    'series': {
      for (final metric in metrics)
        metric: {
          'snapshots': [
            for (final one in snapshots)
              if (one.metrics.containsKey(metric))
                {'date': one.day, 'value': one.metrics[metric]},
          ],
          'daily': _rolling(daily, metric),
        },
    },
    'rolling_days': _days,
  };
}

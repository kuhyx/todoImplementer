/// What each prompt cost. Python: `tokens_api/prompt_cost.py`.
library;

import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/captions.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/overview.dart';
import 'package:token_store/src/api/rows.dart';
import 'package:token_store/src/api/spread.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

/// One number of the panel is the share of so many prompts, the dearest.
const int _top = 10;

/// The dollars from which each group of the histogram starts.
const Map<String, double> _groups = {
  r'< $0.10': 0,
  r'$0.10-0.50': 0.1,
  r'$0.50-1': 0.5,
  r'$1-2': 1,
  r'$2-5': 2,
  r'$5-10': 5,
  r'$10-20': 10,
  r'≥ $20': 20,
};
const String _filteredBy =
    "date range on the prompt's time; cwd, model and scope on its session's"
    ' API calls (any match); the scope also picks the cost side';

List<Json> _prompts(Database db, Filters filters) {
  final sessions = {
    for (final row in db.select(
      'SELECT DISTINCT main_key FROM turns WHERE$kTurnsClause',
      filters.values,
    ))
      row.columnAt(0),
  };
  final rows = <Json>[];
  for (final row in db.select(
    'SELECT key, idx, ts, text, usd_own, usd_sub, active_s, calls'
    ' FROM prompt_summary WHERE ts BETWEEN ? AND ? ORDER BY ts',
    [filters.since, filters.until],
  )) {
    final own = ((row['usd_own'] ?? 0.0) as num).toDouble();
    final sub = ((row['usd_sub'] ?? 0.0) as num).toDouble();
    if (!sessions.contains(row['key'])) continue;
    if (filters.scope == 'sub' && sub <= 0) continue;
    rows.add({
      for (final name in const ['ts', 'key', 'idx']) name: row[name],
      'text': row['text'] ?? '',
      'usd_own': own,
      'usd_sub': sub,
      'usd': switch (filters.scope) {
        'main' => own,
        'sub' => sub,
        _ => own + sub,
      },
      'total': own + sub,
      'active_s': row['active_s'],
      'calls': row['calls'],
    });
  }
  // Equal ones keep the order of their time.
  return falling(rows, const ['usd']);
}

double? _mean(List<double> values) =>
    values.isEmpty ? null : pythonSum(values) / values.length;

List<Json> _daily(List<Json> rows) {
  final days = <String, List<double>>{};
  for (final row in rows) {
    final day = dayOf((row['ts']! as num).toDouble());
    (days[day] ??= []).add(row['usd']! as double);
  }
  return [
    for (final MapEntry(:key, :value) in byName<List<double>>(days))
      {
        'day': key,
        'prompts': value.length,
        'median_usd': medianOf(value),
        'mean_usd': _mean(value),
        'usd': pythonSum(value),
      },
  ];
}

/// The panel.
Json prompts(Database db, Filters filters) {
  final rows = _prompts(db, filters);
  final costs = [for (final row in rows) row['usd']! as double];
  final total = pythonSum(costs);
  final counts = List.filled(_groups.length, 0);
  final edges = _groups.values.toList();
  for (final cost in costs) {
    counts[bucketAt(cost, edges)]++;
  }
  return {
    'caption': kPromptCost,
    'filtered_by': _filteredBy,
    'totals': {
      'prompts': rows.length,
      'usd': total,
      'median_usd': medianOf(costs),
      'mean_usd': _mean(costs),
      'top10_share': ratio(pythonSum(costs.take(_top)), total),
    },
    'daily': _daily(rows),
    'histogram': [
      for (final (at, name) in _groups.keys.indexed)
        {'bucket': name, 'prompts': counts[at]},
    ],
    'prompts': rows,
  };
}

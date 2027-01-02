/// The spend of each day and week. Python: `tokens_api/overview.py`.
library;

import 'dart:math';

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

/// The clause that the panels over `turns` share, for [Filters.values].
const String kTurnsClause =
    " ts BETWEEN ? AND ? AND (? = '' OR cwd = ? OR cwd LIKE ? || '/%')"
    " AND (? = '' OR model_group(model) = ?) AND (? = -1 OR is_sub = ?)";

// A context of more than 300000 tokens is over the budget.
const String _daily =
    'SELECT day, SUM(usd), COUNT(*),'
    ' SUM(CASE WHEN is_sub = 1 THEN usd ELSE 0 END),'
    " SUM(CASE WHEN model LIKE '%opus%' THEN usd ELSE 0 END),"
    ' SUM(CASE WHEN context > 300000 THEN usd ELSE 0 END),'
    ' SUM(CASE WHEN cwd = ? THEN usd ELSE 0 END)'
    ' FROM turns WHERE$kTurnsClause GROUP BY day ORDER BY day';

const String _others =
    'SELECT day, COUNT(*), SUM(usd_est) FROM aggregate_sessions'
    ' WHERE started BETWEEN ? AND ? AND session_id NOT IN'
    ' (SELECT key FROM session_summary)'
    " AND (? = '' OR cwd = ? OR cwd LIKE ? || '/%')"
    ' GROUP BY day ORDER BY day';

/// The rows of [_daily]; [home] is the folder of the user.
List<List<Object?>> dailyRows(Database db, Filters filters, String home) => [
  for (final row in db.select(_daily, [home, ...filters.values])) row.values,
];

List<Json> _days(List<List<Object?>> rows) => [
  for (final [day, usd!, calls!, sub!, opus!, over!, atHome!] in rows)
    {
      'day': day,
      'usd': usd,
      'calls': calls,
      'usd_per_call': ratio(usd as num, calls as int),
      'sub_share': ratio(sub as num, usd),
      'opus_share': ratio(opus as num, usd),
      'over_share': ratio(over as num, usd),
      'home_share': ratio(atHome as num, usd),
    },
];

List<Json> _weeks(List<List<Object?>> rows) {
  // The days come in order, so the weeks do too.
  final weeks = <String, (double, int)>{};
  for (final [day, usd, calls, ...] in rows) {
    final week = mondayOf(day! as String);
    final (spent, count) = weeks[week] ?? (0.0, 0);
    weeks[week] = (spent + (usd! as num), count + (calls! as int));
  }
  return [
    for (final MapEntry(:key, :value) in weeks.entries)
      {'week': key, 'usd': value.$1, 'calls': value.$2},
  ];
}

Json _tiles(Database db, Filters filters, List<List<Object?>> rows) {
  final [first, last] = db
      .select(
        'SELECT MIN(ts), MAX(ts) FROM turns WHERE$kTurnsClause',
        filters.values,
      )
      .single
      .values;
  final usd = pythonSum([for (final row in rows) (row[1]! as num).toDouble()]);
  final calls = rows.fold(0, (sum, row) => sum + (row[2]! as int));
  final span = ((last ?? 0) as num) - ((first ?? 0) as num);
  final [active, sessions] = db
      .select(
        'SELECT SUM(active_s), COUNT(*) FROM session_summary'
        ' WHERE first_ts BETWEEN ? AND ?',
        [filters.since, filters.until],
      )
      .single
      .values;
  return {
    'usd': usd,
    'calls': calls,
    'usd_per_day': calls == 0 ? 0.0 : usd / (max(span, 60) / 86400),
    'usd_per_call': ratio(usd, calls),
    'active_h': ((active ?? 0) as num) / 3600,
    'sessions': sessions,
  };
}

/// The panel.
Json overview(Database db, Filters filters, String home) {
  final rows = dailyRows(db, filters, home);
  final factor = double.parse(metaOf(db, 'autopsy_calibration') ?? '1');
  return {
    'tiles': _tiles(db, filters, rows),
    'daily': _days(rows),
    'weekly': _weeks(rows),
    'aggregate': [
      for (final row in db.select(_others, [
        filters.since,
        filters.until,
        ...filters.folder,
      ]))
        {
          'day': row.columnAt(0),
          'sessions': row.columnAt(1),
          'usd_est': double.parse(
            pythonFixed((row.columnAt(2) as num) * factor, 2),
          ),
        },
    ],
    'prompts': [
      for (final row in db.select(
        'SELECT day, prompts FROM prompt_activity'
        ' WHERE day BETWEEN ? AND ? ORDER BY day',
        [dayOf(filters.since), dayOf(filters.until)],
      ))
        {'day': row.columnAt(0), 'prompts': row.columnAt(1)},
    ],
  };
}

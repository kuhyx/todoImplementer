/// The spend of each month, hour, model and folder, and of each block of 5
/// hours. Python: `tokens_api/spend_more.py`, `spend_more_blocks.py`.
library;

import 'dart:math';

import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/captions.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/overview.dart';
import 'package:token_store/src/api/rows.dart';
import 'package:token_store/src/record.dart';

/// The chart draws a line for each of the last months.
const int _lines = 3;
const int _hour = 3600;
const int _block = 5 * _hour;

List<Json> _cumulative(Database db, Filters filters) {
  final days = [
    for (final row in db.select(
      'SELECT day, SUM(usd) FROM turns WHERE$kTurnsClause'
      ' GROUP BY day ORDER BY 1',
      filters.values,
    ))
      (row.columnAt(0) as String, (row.columnAt(1) as num).toDouble()),
  ];
  final months = {for (final (day, _) in days) day.substring(0, 7)}.toList();
  final shown = months.skip(max(0, months.length - _lines)).toSet();
  final totals = <String, double>{};
  final rows = <Json>[];
  for (final (day, usd) in days) {
    final month = day.substring(0, 7);
    if (!shown.contains(month)) continue;
    final total = totals[month] = (totals[month] ?? 0) + usd;
    rows.add({
      'month': month,
      'dom': int.parse(day.substring(8, 10)),
      'usd': usd,
      'cum_usd': total,
    });
  }
  return rows;
}

List<Json> _shares(
  Database db,
  Filters filters,
  String label,
  String column,
  double total,
) => [
  for (final row in db.select(
    'SELECT $column, SUM(usd), COUNT(*) FROM turns WHERE$kTurnsClause'
    ' GROUP BY $column ORDER BY SUM(usd) DESC',
    filters.values,
  ))
    {
      label: row.columnAt(0),
      'usd': row.columnAt(1),
      'calls': row.columnAt(2),
      'share': ratio(row.columnAt(1) as num, total),
    },
];

/// The spend of each hour of the week; the week starts on Monday.
List<Json> _hours(Database db, Filters filters) => falling(
  [
    for (final row in db.select(
      "SELECT CAST(strftime('%w', ts, 'unixepoch', 'localtime') AS INT),"
      " CAST(strftime('%H', ts, 'unixepoch', 'localtime') AS INT),"
      ' SUM(usd), COUNT(*) FROM turns WHERE$kTurnsClause GROUP BY 1, 2',
      filters.values,
    ))
      {
        'weekday': ((row.columnAt(0) as int) + 6) % 7,
        'hour': row.columnAt(1),
        'usd': row.columnAt(2),
        'calls': row.columnAt(3),
      },
  ],
  const ['usd'],
);

/// A block starts at the full hour of the first call after the last block.
List<Json> _blocks(Database db, Filters filters) {
  final blocks = <Json>[];
  var (end, usd, calls) = (double.negativeInfinity, 0.0, 0);
  for (final row in db.select(
    'SELECT ts, day, usd FROM turns WHERE$kTurnsClause ORDER BY ts',
    filters.values,
  )) {
    final stamp = (row['ts'] as num).toDouble();
    if (stamp >= end) {
      final start = stamp - stamp % _hour;
      (end, usd, calls) = (start + _block, 0.0, 0);
      blocks.add({
        'start': start,
        'end': end,
        'day': row['day'],
        'first_ts': stamp,
      });
    }
    usd += row['usd'] as num;
    calls++;
    blocks.last.addAll({'last_ts': stamp, 'usd': usd, 'calls': calls});
  }
  for (final block in blocks) {
    final (first, last) = (
      block['first_ts']! as double,
      block['last_ts']! as double,
    );
    block['usd_per_hour'] = ratio(
      block['usd']! as double,
      (last - first) / _hour,
    );
  }
  return blocks;
}

List<Json> _blockDays(List<Json> blocks) {
  final days = <String, List<double>>{};
  for (final block in blocks) {
    (days[block['day']! as String] ??= []).add(block['usd']! as double);
  }
  return [
    for (final MapEntry(:key, :value) in byName<List<double>>(days))
      {'day': key, 'blocks': value.length, 'max_block_usd': value.reduce(max)},
  ];
}

/// The panel.
Json spendMore(Database db, Filters filters) {
  final months = <Json>[
    for (final row in db.select(
      'SELECT substr(day, 1, 7), SUM(usd), COUNT(*) FROM turns'
      ' WHERE$kTurnsClause GROUP BY 1 ORDER BY 1 DESC',
      filters.values,
    ))
      {
        'month': row.columnAt(0),
        'usd': row.columnAt(1),
        'calls': row.columnAt(2),
      },
  ];
  final total = amountOf(months, 'usd');
  final blocks = _blocks(db, filters);
  final hours = _hours(db, filters);
  final grid = [for (var day = 0; day < 7; day++) List<num>.filled(24, 0)];
  for (final cell in hours) {
    grid[cell['weekday']! as int][cell['hour']! as int] = cell['usd']! as num;
  }
  final limits = <Json>[
    for (final row in db.select(
      "SELECT day, SUM(count) FROM marks WHERE kind = 'api_error'"
      " AND name LIKE '%limit%' AND$kTurnsClause GROUP BY day ORDER BY MIN(ts)",
      filters.values,
    ))
      {'day': row.columnAt(0), 'errors': row.columnAt(1)},
  ];
  return {
    'caption': kSpendMore,
    'totals': {
      'usd': total,
      'blocks': blocks.length,
      'peak_block_usd': blocks.fold<double>(
        0,
        (most, block) => max(most, block['usd']! as double),
      ),
      'rate_limit_errors': countOf(limits, 'errors'),
    },
    'grid': grid,
    'months': months,
    'cumulative': _cumulative(db, filters),
    'by_model': _shares(db, filters, 'model', 'model_group(model)', total),
    'by_cwd': _shares(db, filters, 'cwd', 'cwd', total),
    'heatmap': hours,
    'blocks': blocks,
    'block_daily': _blockDays(blocks),
    'rate_limits': limits,
  };
}

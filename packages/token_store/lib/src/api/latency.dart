/// How long the answers and the tools take, and how long he thinks. Python:
/// `tokens_api/latency.py`.
library;

import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/captions.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/model_group.dart';
import 'package:token_store/src/api/overview.dart';
import 'package:token_store/src/api/rows.dart';
import 'package:token_store/src/api/spread.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

/// The seconds from which each group of the histogram starts.
const Map<String, int> _groups = {
  '<10s': 0,
  '10-30s': 10,
  '30s-1m': 30,
  '1-5m': 60,
  '5-15m': 300,
  '15m-1h': 900,
  '1-4h': 3600,
  '4h+': 14400,
};
const List<double> _shares = [0.5, 0.9, 0.99];

/// The seconds of each name, as rows that call the name [label].
List<Json> _grouped(
  Iterable<(String, double)> pairs,
  String label,
  List<double> shares,
) {
  final groups = <String, List<double>>{};
  for (final (name, value) in pairs) {
    (groups[name] ??= []).add(value);
  }
  return [
    for (final MapEntry(:key, :value) in groups.entries)
      {
        label: key,
        'calls': value.length,
        'total_s': pythonSum(value),
        ...percentiles(value, shares),
      },
  ];
}

/// The seconds between an answer and the next prompt of its session.
List<double> _gaps(Database db, Filters filters) {
  final prompts = {
    for (final row in db.select('SELECT key, idx, ts FROM prompts'))
      (row['key'], row['idx']): (row['ts'] as num).toDouble(),
  };
  final gaps = <double>[];
  for (final row in db.select(
    'SELECT key, prompt_idx, MAX(ts) AS last FROM turns'
    ' WHERE is_sub = 0 AND$kTurnsClause GROUP BY key, prompt_idx',
    filters.values,
  )) {
    final at = row['prompt_idx'] as int?;
    final next = at == null ? null : prompts[(row['key'], at + 1)];
    final last = (row['last'] as num).toDouble();
    if (next != null && next >= last) gaps.add(next - last);
  }
  return gaps;
}

/// The panel.
Json latency(Database db, Filters filters) {
  final calls = [
    for (final row in db.select(
      'SELECT day, model, latency_s FROM turn_detail'
      ' WHERE latency_s > 0 AND$kTurnsClause',
      filters.values,
    ))
      (
        row['day'] as String,
        groupOf(row['model'] as String),
        (row['latency_s'] as num).toDouble(),
      ),
  ];
  final tools = _grouped(
    [
      for (final row in db.select(
        'SELECT name, end_ts - ts AS took FROM calls'
        ' WHERE end_ts >= ts AND$kTurnsClause',
        filters.values,
      ))
        (row['name'] as String, (row['took'] as num).toDouble()),
    ],
    'name',
    const [0.5, 0.95],
  );
  final daily = {
    for (final row in _grouped(
      [for (final (day, _, took) in calls) (day, took)],
      'day',
      _shares,
    ))
      row['day']! as String: row,
  };
  final gaps = _gaps(db, filters);
  final counts = List.filled(_groups.length, 0);
  final edges = _groups.values.toList();
  for (final gap in gaps) {
    counts[bucketAt(gap, edges)]++;
  }
  return {
    'caption': kLatency,
    'daily': [for (final entry in byName(daily)) entry.value],
    'models': falling(
      _grouped(
        [for (final (_, model, took) in calls) (model, took)],
        'model',
        _shares,
      ),
      const ['calls'],
    ),
    'tools': falling(tools, const ['total_s']),
    'think': {
      'prompts': gaps.length,
      ...percentiles(gaps, const [0.5, 0.9]),
    },
    'think_histogram': [
      for (final (at, name) in _groups.keys.indexed)
        {'bucket': name, 'prompts': counts[at]},
    ],
  };
}

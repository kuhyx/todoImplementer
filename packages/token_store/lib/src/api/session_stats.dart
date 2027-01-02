/// How sessions spread over cost, length and time. Python:
/// `tokens_api/session_stats.py`.
library;

import 'dart:math';

import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/captions.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/overview.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

/// Sessions with a call in the same ten minutes run side by side.
const int _slot = 600;
const int _lastPosition = 200;

/// The name of each group and the first value that is over it.
typedef Buckets = List<(String, double)>;

const Buckets _costs = [
  (r'<$0.50', 0.5),
  (r'$0.50-1', 1),
  (r'$1-2', 2),
  (r'$2-5', 5),
  (r'$5-10', 10),
  (r'$10-20', 20),
  (r'$20-50', 50),
  (r'$50-100', 100),
  (r'$100+', double.infinity),
];
const Buckets _positions = [
  ('1', 2),
  ('2-5', 6),
  ('6-10', 11),
  ('11-25', 26),
  ('26-50', 51),
  ('51-100', 101),
  ('101-200', 201),
];
const Buckets _prompts = [
  ('0', 1),
  ('1', 2),
  ('2', 3),
  ('3-5', 6),
  ('6-10', 11),
  ('11-20', 21),
  ('21-50', 51),
  ('51+', double.infinity),
];
const Buckets _interrupts = [
  ('0', 1),
  ('1', 2),
  ('2', 3),
  ('3-5', 6),
  ('6+', double.infinity),
];

/// The group of [value].
String bucketOf(num value, Buckets buckets) =>
    buckets.firstWhere((one) => value < one.$2).$1;

List<Json> _histogram(Iterable<num> values, Buckets buckets) {
  final counts = <String, int>{for (final (name, _) in buckets) name: 0};
  for (final value in values) {
    final name = bucketOf(value, buckets);
    counts[name] = counts[name]! + 1;
  }
  return [
    for (final MapEntry(:key, :value) in counts.entries)
      {'bucket': key, 'sessions': value},
  ];
}

List<Json> _position(Database db, Filters filters) {
  final found = <String, (int, double)>{
    for (final (name, _) in _positions) name: (0, 0),
  };
  for (final row in db.select(
    'SELECT pos, COUNT(*), AVG(usd) FROM (SELECT ts, cwd, model, is_sub, usd,'
    ' ROW_NUMBER() OVER (PARTITION BY key ORDER BY ts) AS pos FROM turns)'
    ' WHERE$kTurnsClause AND pos <= ? GROUP BY pos',
    [...filters.values, _lastPosition],
  )) {
    final name = bucketOf(row.columnAt(0) as int, _positions);
    final (calls, usd) = found[name]!;
    final count = row.columnAt(1) as int;
    found[name] = (calls + count, usd + (row.columnAt(2) as num) * count);
  }
  return [
    for (final MapEntry(:key, value: (calls, usd)) in found.entries)
      {'bucket': key, 'calls': calls, 'mean_usd': ratio(usd, calls)},
  ];
}

List<Json> _daily(List<(String, double, String)> turns) {
  final firstDay = <String, String>{};
  final slots = <int, (String, Set<String>)>{};
  for (final (key, at, day) in turns) {
    firstDay.putIfAbsent(key, () => day);
    (slots[(at / _slot).floor()] ??= (day, {})).$2.add(key);
  }
  final started = <String, int>{};
  for (final day in firstDay.values) {
    started[day] = (started[day] ?? 0) + 1;
  }
  final most = <String, int>{};
  for (final (day, keys) in slots.values) {
    most[day] = max(most[day] ?? 0, keys.length);
  }
  return [
    for (final day in most.keys.toList()..sort())
      {'day': day, 'sessions': started[day] ?? 0, 'max_concurrent': most[day]},
  ];
}

Map<String, int> _counts(ResultSet rows) => {
  for (final row in rows) row.columnAt(0) as String: row.columnAt(1) as int,
};

/// The panel.
Json sessionStats(Database db, Filters filters) {
  final cost = <String, double>{};
  final turns = <(String, double, String)>[];
  for (final row in db.select(
    'SELECT main_key, ts, day, usd FROM turns WHERE$kTurnsClause'
    ' ORDER BY ts, main_key',
    filters.values,
  )) {
    final key = row.columnAt(0) as String;
    cost[key] = (cost[key] ?? 0) + (row.columnAt(3) as num);
    turns.add((
      key,
      (row.columnAt(1) as num).toDouble(),
      row.columnAt(2) as String,
    ));
  }
  final prompts = _counts(
    db.select('SELECT key, COUNT(*) FROM prompts GROUP BY key'),
  );
  final interrupts = _counts(
    db.select(
      'SELECT main_key, SUM(count) FROM marks'
      " WHERE kind = 'interrupt' AND$kTurnsClause GROUP BY main_key",
      filters.values,
    ),
  );
  final stops = [for (final key in cost.keys) interrupts[key] ?? 0];
  final usd = pythonSum(cost.values);
  return {
    'caption': kSessionStats,
    'totals': {
      'sessions': cost.length,
      'usd': usd,
      'usd_per_session': ratio(usd, cost.length),
      'interrupts': stops.fold(0, (sum, count) => sum + count),
    },
    'cost_hist': _histogram(cost.values, _costs),
    'position': _position(db, filters),
    'prompts_hist': _histogram([
      for (final key in cost.keys) prompts[key] ?? 0,
    ], _prompts),
    'interrupts_hist': _histogram(stops, _interrupts),
    'daily': _daily(turns),
  };
}

/// How the context grows in a session, and what hands it over. Python:
/// `tokens_api/context_growth.py`, `context_growth_handoffs.py`.
library;

import 'dart:math';

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/captions.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/overview.dart';
import 'package:token_store/src/api/rows.dart';
import 'package:token_store/src/api/spread.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

/// The curves of so many sessions are drawn, the dearest first.
const int _curves = 10;
const int _perChart = 3;

/// A longer curve is thinned to about so many points.
const int _points = 120;
const int _high = 250000;
const int _higher = 300000;
const Map<String, int> _groups = {
  '0-50k': 0,
  '50-100k': 50000,
  '100-150k': 100000,
  '150-200k': 150000,
  '200-250k': 200000,
  '250-300k': _high,
  '300k+': _higher,
};

/// A longer prompt is cut here.
const int _shown = 200;

typedef _Calls = List<(int, double)>;

List<Json> _thin(_Calls calls, int longest) {
  final step = max(1, (longest / _points).ceil());
  return [
    for (var at = 0; at < calls.length; at += step)
      {'call': at + 1, 'context': calls[at].$1},
    if ((calls.length - 1) % step != 0)
      {'call': calls.length, 'context': calls.last.$1},
  ];
}

List<Json> _growth(List<Json> dearest, Map<String, _Calls> series) {
  final out = <Json>[];
  for (var start = 0; start < dearest.length; start += _perChart) {
    final chart = dearest.skip(start).take(_perChart);
    final longest = chart.map((row) => row['calls']! as int).reduce(max);
    for (final row in chart) {
      out.add({
        'chart': start ~/ _perChart + 1,
        for (final name in const ['key', 'title', 'usd', 'max_context'])
          name: row[name],
        'points': _thin(series[row['key']]!, longest),
      });
    }
  }
  return out;
}

List<Json> _histogram(Iterable<(int, double)> calls) {
  final edges = _groups.values.toList();
  final counts = List.filled(edges.length, 0);
  final usd = List<double>.filled(edges.length, 0);
  for (final (context, cost) in calls) {
    final at = bucketAt(context, edges);
    counts[at]++;
    usd[at] += cost;
  }
  return [
    for (final (at, name) in _groups.keys.indexed)
      {'bucket': name, 'calls': counts[at], 'usd': usd[at]},
  ];
}

Json _session(String key, Object title, _Calls calls) {
  int over(int limit) => calls.where((call) => call.$1 > limit).length;
  return {
    'key': key,
    'title': title,
    'max_context': calls.map((call) => call.$1).reduce(max),
    'calls': calls.length,
    'calls_over_250k': over(_high),
    'calls_over_300k': over(_higher),
    'usd_over_300k': pythonSum([
      for (final (context, usd) in calls)
        if (context > _higher) usd,
    ]),
    'usd': pythonSum([for (final (_, usd) in calls) usd]),
  };
}

List<Json> _handoffs(Database db, Filters filters) {
  List<Row> rows(String statement) =>
      db.select(statement, filters.values).toList();
  final seen = {
    for (final row in rows(
      'SELECT DISTINCT key, prompt_idx FROM turns WHERE$kTurnsClause',
    ))
      (row['key'], row['prompt_idx']),
  };
  Json event(Row row, String source, Object? detail) => {
    'ts': row['ts'],
    'key': row['key'],
    'source': source,
    'detail': detail,
  };
  return falling(
    [
      for (final row in rows(
        "SELECT ts, key, target FROM calls WHERE name = 'Write'"
        " AND target LIKE '%handoff%' AND$kTurnsClause",
      ))
        event(row, 'write', row['target']),
      for (final row in rows(
        "SELECT ts, key, kind || ': ' || detail AS text FROM marks"
        " WHERE detail LIKE '%handoff%' AND$kTurnsClause",
      ))
        event(row, 'mark', row['text']),
      for (final row in db.select(
        "SELECT key, idx, ts, text FROM prompts WHERE text LIKE '%handoff%'",
      ))
        if (seen.contains((row['key'], row['idx'])))
          event(row, 'prompt', firstOf(row['text'] as String, _shown)),
    ],
    const ['ts'],
  );
}

/// The panel.
Json contextGrowth(Database db, Filters filters) {
  final titles = <Object?, Object?>{
    for (final row in db.select('SELECT key, title FROM session_summary'))
      row['key']: row['title'],
  };
  final series = <String, _Calls>{};
  final mains = <String, Object?>{};
  for (final row in db.select(
    'SELECT key, main_key, context, usd FROM turns WHERE$kTurnsClause'
    ' ORDER BY key, ts',
    filters.values,
  )) {
    final key = row['key'] as String;
    mains[key] = row['main_key'];
    (series[key] ??= []).add((
      row['context'] as int,
      (row['usd'] as num).toDouble(),
    ));
  }
  final all = [for (final calls in series.values) ...calls];
  final sessions = [
    for (final MapEntry(:key, :value) in series.entries)
      _session(key, titles[mains[key]] ?? '', value),
  ];
  final dearest = sortedBy(sessions, (a, b) {
    final found = compareFalling(a, b, const ['usd']);
    return found != 0
        ? found
        : compareByCodePoint(a['key']! as String, b['key']! as String);
  }).take(_curves).toList();
  return {
    'caption': kContextGrowth,
    'percentiles': percentiles(
      [for (final (context, _) in all) context],
      const [0.5, 0.9, 0.99],
    ),
    'histogram': _histogram(all),
    'growth': _growth(dearest, series),
    'crossings': falling(
      sessions.where((row) => row['calls_over_250k'] != 0),
      const ['usd_over_300k', 'max_context'],
    ),
    'handoffs': _handoffs(db, filters),
  };
}

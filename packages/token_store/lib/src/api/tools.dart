/// How the calls of the tools went. Python: `tokens_api/tools.py`.
library;

import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/anomalies.dart';
import 'package:token_store/src/api/captions.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/overview.dart';
import 'package:token_store/src/api/rows.dart';
import 'package:token_store/src/api/spread.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

const List<String> _failed = ['rejected', 'denied', 'hook'];

class _Tally {
  final List<int> _sizes = [];
  final Map<String, int> _kinds = {};
  int _errors = 0;

  void add(int tokens, String kind, {required bool isError}) {
    _sizes.add(tokens);
    _kinds[kind] = (_kinds[kind] ?? 0) + 1;
    if (isError) _errors++;
  }

  Json get row => {
    'calls': _sizes.length,
    'errors': _errors,
    'error_rate': ratio(_errors, _sizes.length),
    'result_p50': percentile(_sizes, 0.5),
    'result_p95': percentile(_sizes, 0.95),
    for (final kind in _failed) kind: _kinds[kind] ?? 0,
    'time_cap': _kinds['time_cap'] ?? 0,
  };
}

List<Json> _ranked(Map<String, _Tally> tallies, String label) => falling(
  [
    for (final MapEntry(:key, :value) in byName<_Tally>(tallies))
      {label: key, ...value.row},
  ],
  const ['calls'],
);

/// The days on which the time cap stopped or refused something, newest first.
List<Json> _timeCap(Database db, Filters filters) {
  final counts = <String, Map<String, int>>{};
  for (final row in db.select(
    "SELECT ts, kind FROM events WHERE source = 'time-cap'"
    ' AND ts BETWEEN ? AND ?',
    [filters.since, filters.until],
  )) {
    final day = counts[dayOf((row['ts'] as num).toDouble())] ??= {};
    final kind = row['kind'] as String;
    day[kind] = (day[kind] ?? 0) + 1;
  }
  return [
    for (final MapEntry(key: day, value: kinds) in byName<Map<String, int>>(
      counts,
    ).toList().reversed)
      for (final MapEntry(:key, :value) in byName<int>(kinds))
        {'day': day, 'kind': key, 'count': value},
  ];
}

Json _timeCapTotals(List<Json> rows) {
  final out = {'killed': 0, 'denied': 0, 'unmatched': 0};
  for (final row in rows) {
    final kind = row['kind']! as String;
    final name = kind.startsWith('killed') ? 'killed' : kind;
    out[name] = (out[name] ?? 0) + (row['count']! as int);
  }
  return out;
}

/// The panel.
Json tools(Database db, Filters filters) {
  final names = <String, _Tally>{};
  final families = <String, _Tally>{};
  final all = _Tally();
  for (final row in db.select(
    'SELECT name, family, result_tokens, is_error, error_kind FROM calls'
    ' WHERE$kTurnsClause',
    filters.values,
  )) {
    for (final tally in [
      names[row['name'] as String] ??= _Tally(),
      families[row['family'] as String] ??= _Tally(),
      all,
    ]) {
      tally.add(
        (row['result_tokens'] ?? 0) as int,
        textOr(row['error_kind']),
        isError: (row['is_error'] ?? 0) != 0,
      );
    }
  }
  final batching = <Json>[
    for (final row in db.select(
      'SELECT day, COUNT(*), SUM(batch > 1) FROM calls WHERE$kTurnsClause'
      ' GROUP BY day ORDER BY day DESC',
      filters.values,
    ))
      {
        'day': row.columnAt(0),
        'calls': row.columnAt(1),
        'batched': row.columnAt(2),
        'share': ratio(row.columnAt(2) as int, row.columnAt(1) as int),
      },
  ];
  // An event has no folder, no model and no session.
  final everything =
      filters.cwd.isEmpty && filters.model.isEmpty && filters.scope == 'all';
  final timeCap = everything ? _timeCap(db, filters) : const <Json>[];
  final total = all.row;
  return {
    'caption': kTools,
    'totals': {
      for (final name in const ['calls', 'errors', 'error_rate'])
        name: total[name],
      'failed': {for (final kind in _failed) kind: total[kind]},
      'time_cap_calls': total['time_cap'],
      'time_cap_events': everything ? _timeCapTotals(timeCap) : null,
      'batched_share': ratio(
        countOf(batching, 'batched'),
        total['calls']! as int,
      ),
    },
    'tools': _ranked(names, 'name'),
    'families': _ranked(families, 'family'),
    'loops': loopsIn(db, filters),
    'time_cap': timeCap,
    'batching': batching,
  };
}

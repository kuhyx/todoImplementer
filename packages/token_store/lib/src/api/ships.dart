/// What a part cost that the board shipped, next to a day of sessions that
/// kuhy started himself. Python: `tokens_api/ships.py`.
///
/// Each line of the ledger names the sessions of the cycle that a part shipped
/// in; their cost is split evenly over the parts of that cycle.
library;

import 'dart:convert';

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/rows.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

/// The lines of the ledger in the folder [board]; a torn one is left out.
Iterable<Json> _ledger(String board) =>
    pythonSplitLines(pythonReadText('$board/ships.jsonl') ?? '')
        .map(loadLine)
        .nonNulls
        .where((row) => row['sessions'] is List);

int _cycleOf(Json row) =>
    pythonTruthOf(row['cycle']) ? wholeOf(row['cycle']) : 1;

Map<Object?, ({double usd, int calls})> _costs(
  Database db,
  Iterable<Object?> ids,
) => {
  for (final row in db.select(
    'SELECT key, usd, calls FROM session_summary'
    ' WHERE key IN (SELECT value FROM json_each(?))',
    [jsonEncode(ids.toList())],
  ))
    row['key']: (
      usd: (row['usd'] as num? ?? 0).toDouble(),
      calls: row['calls'] as int? ?? 0,
    ),
};

List<Json> _shipped(Database db, Filters filters, String board) {
  final cycles = <(String, int), List<Json>>{};
  for (final row in _ledger(board)) {
    final at = pythonInstantOf(row['at']);
    if (at == null) continue;
    final stamp = secondsOf(at);
    if (stamp < filters.since || stamp > filters.until) continue;
    (cycles[(pythonStrOf(row['card']), _cycleOf(row))] ??= []).add(row);
  }
  Set<Object?> sessionsOf(Iterable<Json> rows) => {
    for (final row in rows) ...row['sessions']! as List<Object?>,
  };
  final costs = _costs(db, sessionsOf(cycles.values.expand((rows) => rows)));
  final out = <Json>[];
  for (final rows in cycles.values) {
    final ids = sessionsOf(rows);
    final found = ids.map((id) => costs[id]).nonNulls;
    final usd = pythonSum(found.map((cost) => cost.usd));
    final parts = {for (final row in rows) row['part']}.length;
    for (final row in rows) {
      out.add({
        'part': pythonStrOf(row['part']),
        'title': textOr(row['title']),
        'repo': textOr(row['repo']),
        'cycle': _cycleOf(row),
        'at': pythonStrOf(row['at']),
        'parts': parts,
        'sessions': ids.length,
        'calls': found.fold<int>(0, (sum, cost) => sum + cost.calls),
        'cycle_usd': usd,
        'usd': usd / parts,
      });
    }
  }
  return sortedBy(out, (a, b) {
    final found = compareByCodePoint(b['at']! as String, a['at']! as String);
    return found != 0
        ? found
        : compareByCodePoint(b['part']! as String, a['part']! as String);
  });
}

List<Json> _manual(
  Database db,
  Filters filters,
  String board,
  Set<String> started,
) {
  final days = <String, ({int sessions, int calls, double usd})>{};
  for (final row in db.select(
    'SELECT key, first_ts, usd, calls FROM session_summary'
    ' WHERE first_ts BETWEEN ? AND ?'
    " AND (? = '' OR cwd = ? OR cwd LIKE ? || '/%')"
    " AND (cwd IS NULL OR cwd NOT LIKE ? || '/%')",
    [filters.since, filters.until, ...filters.folder, board],
  )) {
    if (started.contains(row['key'])) continue;
    final day = dayOf((row['first_ts'] as num).toDouble());
    final sum = days[day] ?? (sessions: 0, calls: 0, usd: 0.0);
    days[day] = (
      sessions: sum.sessions + 1,
      calls: sum.calls + (row['calls'] as int? ?? 0),
      usd: sum.usd + (row['usd'] as num? ?? 0),
    );
  }
  return [
    for (final MapEntry(:key, :value) in byName(days).toList().reversed)
      {
        'day': key,
        'sessions': value.sessions,
        'calls': value.calls,
        'usd': value.usd,
        'mean_usd': value.usd / value.sessions,
      },
  ];
}

/// Both tables and the numbers that compare them; [started] are the sessions
/// of the runs in the folder [board].
Json ships(Database db, Filters filters, String board, Set<String> started) {
  final parts = _shipped(db, filters, board);
  final days = _manual(db, filters, board, started);
  final (shipped, manual) = (amountOf(parts, 'usd'), amountOf(days, 'usd'));
  final sessions = countOf(days, 'sessions');
  return {
    'shipped': parts,
    'manual': days,
    'compare': {
      'shipped_parts': parts.length,
      'shipped_usd': shipped,
      'usd_per_part': ratio(shipped, parts.length) ?? 0.0,
      'manual_sessions': sessions,
      'manual_usd': manual,
      'usd_per_session': ratio(manual, sessions) ?? 0.0,
      'usd_per_day': ratio(manual, days.length) ?? 0.0,
    },
  };
}

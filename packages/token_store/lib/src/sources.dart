/// What does not come from a transcript: the snapshots, the levers, the sums
/// of deleted sessions and the logs.
///
/// Each part replaces its own rows, so every complete pass runs them all.
library;

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/files.dart';
import 'package:token_store/src/levers.dart';
import 'package:token_store/src/models.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/places.dart';
import 'package:token_store/src/prices.dart';
import 'package:token_store/src/record.dart';
import 'package:token_store/src/schema.dart';
import 'package:token_store/src/store.dart';

/// A larger number counts milliseconds, not seconds.
const double _epochMs = 100000000000;

double? _stamp(Object? raw) => switch (raw) {
  final num value => value > _epochMs ? value / 1000 : value.toDouble(),
  final String text => switch (pythonInstantOf(text)) {
    final instant? => instant.microsecondsSinceEpoch / 1000000,
    null => null,
  },
  _ => null,
};

/// Runs all parts.
void readSources(Database db, Places places, PriceBook book) {
  _snapshots(db, places.report);
  _levers(db, places.report);
  _autopsy(db, places, book);
  _logs(db, places);
}

void _snapshots(Database db, String report) {
  for (final name in namesIn('$report/history')) {
    if (!name.endsWith('.json')) continue;
    final snap = readObject('$report/history/$name');
    if (snap == null) continue;
    final window = objectOf(snap['window']) ?? const {};
    db.execute('INSERT OR REPLACE INTO snapshots VALUES (?,?,?,?,?)', [
      ...[PythonPath(name).stem, snap['generated']],
      ...[window['since'], window['until']],
      pythonJsonEncode(snap['metrics'] ?? const <String, Object?>{}),
    ]);
  }
}

void _levers(Database db, String report) {
  final made = [
    for (final row in db.select('SELECT name, generated FROM snapshots'))
      (
        ts: _stamp(row['generated']) ?? 0.0,
        day: firstOf(row['name'] as String, 10),
      ),
  ];
  final weekly = pythonReadText('$report/WEEKLY.md');
  final printed = [
    for (final row in db.select(
      'SELECT ts, markdown FROM lever_tables ORDER BY ts',
    ))
      (row['ts'] as double, row['markdown'] as String),
    if (weekly != null) (changedAt('$report/WEEKLY.md') ?? 0, weekly),
  ];
  final tables = <String, String>{};
  for (final (ts, markdown) in printed) {
    if (made.isEmpty) break;
    // A table is of the snapshot whose time is nearest.
    final day = minBy(made, (snap) => (snap.ts - ts).abs()).day;
    tables.putIfAbsent(day, () => markdown);
  }
  db.execute('DELETE FROM levers');
  insertAll(db, 'levers', [
    for (final row in leversOf(report, tables))
      [
        ...[row.source, row.date, row.lever, row.metric, row.baseline],
        ...[row.predicted, row.actual, if (row.isLowerBetter) 1 else 0],
        ...[row.status, row.outcome, row.detail],
      ],
  ]);
}

/// The only numbers of sessions whose transcripts are gone.
///
/// They add up each record and not each message, about twice as much, without
/// the models and the subagents. So they are scaled by calls for each record,
/// priced as the newest Opus and compared with the sessions that both sources
/// have; they never go into the tables of a session.
void _autopsy(Database db, Places places, PriceBook book) {
  final price = book.forModel(newestModel('opus', places.models));
  for (final row in readLines('${places.claude}/autopsy/sessions.jsonl')) {
    final meta = objectOf(row['meta']) ?? const {};
    final tokens = objectOf(row['tokens']) ?? const {};
    final started = _stamp(meta['started_at']);
    final records = _number(objectOf(row['counts'])?['assistant_msgs']);
    if (started == null || records == 0) continue;
    final turns = _number(objectOf(row['turns'])?['api_turns']);
    final calls = turns == 0 ? records : turns;
    final [input, written, read, output] = [
      for (final kind in const ['input', 'cache_write', 'cache_read', 'output'])
        _number(tokens[kind]),
    ];
    final usd =
        (input * price.input +
            written * price.input * kWrite1h +
            read * price.cacheRead +
            output * price.output) /
        kPerMillion;
    db.execute(
      'INSERT OR REPLACE INTO aggregate_sessions'
      ' VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
      [
        ...[row['session_id'], 'autopsy', dayOf(started), started],
        ...[meta['cwd'], meta['title'], input, written, read, output],
        ...[calls, records, usd * (calls / records)],
      ],
    );
  }
  final sums = db
      .select(
        'SELECT SUM(a.usd_est) AS est, SUM(s.usd_main) AS spent'
        ' FROM aggregate_sessions a'
        ' JOIN session_summary s ON s.key = a.session_id',
      )
      .first;
  final est = doubleOf(sums['est']) ?? 0;
  final spent = doubleOf(sums['spent']) ?? 0;
  final factor = est == 0 || spent == 0 ? 1.0 : spent / est;
  setMeta(db, 'autopsy_calibration', pythonFloat(factor));
}

num _number(Object? value) => value is num ? value : 0;

void _logs(Database db, Places places) {
  final days = <String, int>{};
  for (final row in readLines('${places.claude}/history.jsonl')) {
    final stamp = _stamp(row['timestamp']);
    if (stamp == null) continue;
    days.update(dayOf(stamp), (n) => n + 1, ifAbsent: () => 1);
  }
  // Nothing is deleted: the days that the log lost stay.
  insertAll(
    db,
    'prompt_activity',
    [
      for (final MapEntry(:key, :value) in days.entries) [key, value],
    ],
    onConflict:
        'ON CONFLICT(day) DO UPDATE'
        ' SET prompts = MAX(prompts, excluded.prompts)',
  );
  final sizes = '${places.report}/task-size';
  for (final (name, path, kind) in [
    ('time-cap', '${places.claude}/logs/time-cap.jsonl', 'event'),
    ('task-size-miss', '$sizes/misses.jsonl', 'kind'),
  ]) {
    insertAll(db, 'events', [
      for (final row in readLines(path))
        [
          ...[name, _stamp(row['ts']), pythonStrOf(row[kind])],
          firstOf(textOr(row['command'], textOr(row['first_prompt'])), 200),
        ],
    ], onConflict: 'ON CONFLICT DO NOTHING');
  }
  // The first estimate of a session is the one from before its work.
  insertAll(db, 'estimates', [
    for (final row in readLines('$sizes/verdicts.jsonl'))
      if (row['status'] == 'ok')
        if (objectOf(row['verdict'])?['est_calls'] case final int calls)
          [row['session'], calls],
  ], onConflict: 'ON CONFLICT DO NOTHING');
}

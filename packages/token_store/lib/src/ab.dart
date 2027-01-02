/// The A/B test of subagents, Sonnet against Opus, joined to the store.
///
/// A line of the log names the use of the tool `Agent`. Its subagent was
/// `redo`ne when a later one has nearly the same description, had a
/// `followup` when a message went to it, and a `correction` when the next
/// prompt sounds like one.
library;

import 'dart:math';

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/arms.dart';
import 'package:token_store/src/files.dart';
import 'package:token_store/src/record.dart';
import 'package:token_store/src/schema.dart';
import 'package:token_store/src/store.dart';

/// Two descriptions that share this part of their words are one task.
const double kRedo = 0.6;

const Set<String> _errors = {
  'error', 'aborted', 'killed', 'failed', 'cancelled', //
};
final RegExp _correction = pythonRegExp(
  [
    r'^\W*no\b', r'\bwrong\b', r"\bthat'?s not\b", r'\bthat is not\b', //
    r'\bincorrect\b', r'\brevert\b', r'\byou missed\b',
  ].join('|'),
  ignoreCase: true,
);
final RegExp _word = RegExp('[a-z0-9]+');

typedef _Joined = ({String arm, String use, Outcome row});

/// The part of the words of [a] and [b] that both have.
double jaccard(String a, String b) {
  Set<String> words(String text) => {
    for (final match in _word.allMatches(text.toLowerCase())) match[0]!,
  };
  final (left, right) = (words(a), words(b));
  final all = left.union(right).length;
  return all == 0 ? 0 : left.intersection(right).length / all;
}

/// Whether the prompt [text] corrects the answer before it.
bool isCorrection(String text) => _correction.hasMatch(text);

double _orElse(Object? value, double other) =>
    value is double && value != 0 ? value : other;

Outcome? _outcome(Database db, String use) {
  final call = db.select(
    'SELECT key, agent_id, ts, description, result_ts, status'
    ' FROM agent_calls WHERE tool_use_id = ?',
    [use],
  ).firstOrNull;
  if (call == null) return null;
  final key = call['key'] as String;
  final agent = call['agent_id'] as String;
  final ts = call['ts'] as double;
  final answered = _orElse(call['result_ts'], ts);
  final main = key.split('/').first;
  final sub = db.select(
    'SELECT usd, wall_s, last_ts FROM subagent_link WHERE sub_key = ?',
    ['$main/agent-$agent'],
  ).firstOrNull;
  final ended = sub == null ? answered : _orElse(sub['last_ts'], 0);
  final returned = max(answered, ended);
  final later = db.select(
    'SELECT description FROM agent_calls WHERE key = ? AND ts > ?',
    [key, returned],
  );
  final messages = db.select(
    'SELECT 1 FROM sent_messages WHERE key = ? AND to_agent = ? AND ts > ?'
    ' LIMIT 1',
    [key, agent, returned],
  );
  final next = db.select(
    'SELECT text FROM prompts WHERE key = ? AND ts > ? ORDER BY ts LIMIT 1',
    [main, returned],
  );
  final tag = db.select('SELECT final_tag FROM session_summary WHERE key = ?', [
    main,
  ]).firstOrNull;
  final text = call['description'] as String;
  return (
    key: key,
    ts: ts,
    usd: sub == null ? 0 : _orElse(sub['usd'], 0),
    duration: sub == null ? answered - ts : _orElse(sub['wall_s'], 0),
    isRedone: later.any(
      (row) => jaccard(text, row['description'] as String) >= kRedo,
    ),
    isFollowedUp: messages.isNotEmpty,
    isError: _errors.contains(textOr(call['status']).toLowerCase()),
    isCorrected: next.any((row) => isCorrection(row['text'] as String)),
    tag: textOr(tag?['final_tag'], 'untagged'),
  );
}

(Json, List<_Joined>) _join(Database db, String log, String label) {
  final joined = <_Joined>[];
  var lost = 0;
  for (final line in readLines(log)) {
    final (use, arm) = (textOr(line['tool_use_id']), textOr(line['arm']));
    if (use.isEmpty || arm.isEmpty) continue;
    final row = _outcome(db, use);
    if (row == null || !const ['sonnet', 'opus'].contains(arm)) {
      lost++;
    } else {
      joined.add((arm: arm, use: use, row: row));
    }
  }
  List<Outcome> of(String arm) => [
    for (final item in joined)
      if (item.arm == arm) item.row,
  ];
  return (compareArms(of('sonnet'), of('opus'), lost, label), joined);
}

/// One row for each subagent, so that the board can filter them.
void _store(Database db, List<_Joined> joined) {
  int flag(bool value) => value ? 1 : 0;
  db
    ..execute(kAbRows)
    ..execute('DELETE FROM ab_rows');
  insertAll(db, 'ab_rows', [
    for (final (:arm, :use, :row) in {
      for (final item in joined) item.use: item,
    }.values)
      () {
        final place = db.select(
          'SELECT cwd, model FROM turns WHERE key = ? AND ts <= ?'
          ' ORDER BY ts DESC LIMIT 1',
          [row.key, row.ts],
        ).firstOrNull;
        return [
          ...[use, arm, row.key, row.key.split('/').first],
          flag(row.key.contains('/')),
          ...[place?['cwd'], place?['model'], row.ts, row.usd, row.duration],
          for (final test in kRates.values) flag(test(row)),
          row.tag,
        ];
      }(),
  ]);
}

/// Joins both logs in the folder [logs] again: one for judgment, which is
/// closed, and one for building.
void refreshAb(Database db, String logs) {
  final (judgment, rows) = _join(db, '$logs/agent-ab.jsonl', 'judgment');
  _store(db, rows);
  final (build, _) = _join(db, '$logs/agent-ab-build.jsonl', 'build');
  setMeta(db, 'ab', pythonJsonEncode(judgment));
  setMeta(db, 'ab_build', pythonJsonEncode(build));
}

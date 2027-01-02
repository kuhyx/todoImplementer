/// Writes the rows of one file into the raw tables, in place of the old ones.
library;

import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/files.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/rows.dart';

const List<String> _tables = [
  'turns', 'prompts', 'tool_use', 'agent_calls', 'activity', //
  'lever_tables', 'commits', 'sent_messages', 'calls', 'marks', 'turn_detail',
];

const String _detailColumns =
    'key, main_key, is_sub, cwd, model, ts, day, prompt_idx';

/// Puts [rows] into a table; [into] names it, with its columns if it must, and
/// [onConflict] says what a row does that is there already.
void insertAll(
  Database db,
  String into,
  Iterable<List<Object?>> rows, {
  String onConflict = '',
}) {
  PreparedStatement? statement;
  try {
    for (final row in rows) {
      final marks = List.filled(row.length, '?').join(',');
      statement ??= db.prepare('INSERT INTO $into VALUES ($marks) $onConflict');
      statement.execute(row);
    }
  } finally {
    statement?.close();
  }
}

/// Replaces all that the store has of [facts]; the caller commits.
void writeFacts(Database db, FileFacts facts, String path, FileStamp stamp) {
  final key = facts.key;
  for (final table in _tables) {
    db.execute('DELETE FROM $table WHERE key = ?', [key]);
  }
  final FileFacts(:meta, :cwd) = facts;
  final owner = [key, facts.parent ?? key, if (facts.parent == null) 0 else 1];
  db.execute(
    'INSERT OR REPLACE INTO sessions VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
    [
      key,
      facts.sessionId,
      facts.parent ?? key,
      cwd,
      for (final name in const [
        'agentType', 'description', 'toolUseId', 'parentAgentId', 'model', //
      ])
        _plain(meta[name]),
      facts.span.$1,
      facts.span.$2,
      facts.finalTag,
    ],
  );
  insertAll(db, 'turns', [
    for (final turn in facts.turns)
      [
        ...owner,
        cwd,
        turn.ts,
        dayOf(turn.ts),
        turn.model,
        turn.usd,
        turn.context,
        turn.prompt,
        turn.usage['input_tokens'] ?? 0,
        turn.usage['cache_creation_input_tokens'] ?? 0,
        turn.usage['cache_read_input_tokens'] ?? 0,
        turn.usage['output_tokens'] ?? 0,
      ],
  ]);
  insertAll(db, 'prompts', [
    for (final (:index, :ts, :id, :text) in facts.prompts)
      [key, index, ts, id, text],
  ]);
  insertAll(db, 'tool_use', [
    for (final row in facts.tools)
      [
        ...[key, row.prompt, row.name, row.calls, row.resultTokens],
        ...[row.usd, row.cost.carryUsd],
      ],
  ]);
  insertAll(
    db,
    'agent_calls (key, tool_use_id, agent_id, prompt_idx, ts, description,'
    ' subagent_type, model, result_ts, status)',
    [
      for (final call in facts.agentCalls)
        [
          ...[key, call.toolUseId, call.agentId, call.prompt, call.ts],
          ...[call.description, call.subagentType, call.model],
          ...[call.resultTs, call.status],
        ],
    ],
  );
  insertAll(db, 'activity', [
    for (final (start, end) in facts.activity) [key, start, end],
  ]);
  insertAll(db, 'lever_tables', [
    for (final (ts, table) in facts.leverTables) [key, ts, table],
  ]);
  insertAll(db, 'commits (key, prompt_idx, ts, end_ts, sha, repo)', [
    for (final (:prompt, :ts, :endTs, :sha, :repo) in facts.commits)
      [key, prompt, ts, endTs, sha, repo],
  ]);
  insertAll(db, 'sent_messages', [
    for (final (ts, to) in facts.messages) [key, ts, to],
  ]);
  _writeDetail(db, facts, [...owner, cwd]);
  db.execute('INSERT OR REPLACE INTO files VALUES (?,?,?,?)', [
    path,
    key,
    stamp.size,
    stamp.changed,
  ]);
}

Object? _plain(Object? value) => switch (value) {
  final bool value => value ? 1 : 0,
  num() || String() || null => value,
  _ => '$value',
};

List<Object?> _where(Where where) => [
  where.model, where.ts, dayOf(where.ts), where.prompt, //
];

List<Object?> _cost(Cost cost) => [
  cost.createUsd, cost.carryUsd, cost.carryCalls, //
];

/// Each of these rows repeats whose it is and when, so a filter of the board
/// (days, folder, model) fits these tables too.
void _writeDetail(Database db, FileFacts facts, List<Object?> owner) {
  insertAll(
    db,
    'calls ($_detailColumns, end_ts, name, family, target, sig, batch,'
    ' result_tokens, images, is_error, error_kind, create_usd, carry_usd,'
    ' carry_calls)',
    [
      for (final call in facts.calls)
        [
          ...[...owner, ..._where(call.where), call.endTs, call.name],
          ...[call.family, call.target, call.signature, call.batch],
          ...[call.resultTokens, call.images],
          if (call.errorKind.isEmpty) 0 else 1,
          call.errorKind,
          ..._cost(call.cost),
        ],
    ],
  );
  insertAll(
    db,
    'marks ($_detailColumns, kind, name, detail, count, tokens, extra,'
    ' duration_ms, retry_usd, create_usd, carry_usd, carry_calls)',
    [
      for (final mark in facts.marks)
        [
          ...[...owner, ..._where(mark.where), mark.kind, mark.name],
          ...[mark.detail, mark.count, mark.tokens, mark.extra],
          ...[mark.durationMs, mark.retryUsd, ..._cost(mark.cost)],
        ],
    ],
  );
  insertAll(
    db,
    'turn_detail ($_detailColumns, latency_s, cw_1h, cw_5m, out_text,'
    ' out_tool, out_think, tool_calls)',
    [
      for (final turn in facts.turnDetails)
        [
          ...[...owner, ..._where(turn.where), turn.latency],
          ...[turn.written1h, turn.written5m],
          ...[turn.text, turn.tool, turn.thinking, turn.toolCalls],
        ],
    ],
  );
}

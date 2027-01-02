/// Sums up each main session, its prompts and its subagents from the raw rows.
///
/// A subagent may be read in another pass than its parent, so all comes from
/// the store. A subagent belongs to the prompt with the `Agent` call that
/// started it; the call of an agent of an agent is in the file of its parent,
/// so the way goes up. Without a call the prompt stays null, and the sum of a
/// session is still right.
library;

import 'dart:math';

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/active.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/store.dart';

const int _maxDepth = 8;

typedef _Call = ({
  String key,
  String toolUseId,
  String agentId,
  int prompt,
  String description,
  String type,
});

typedef _Sub = ({
  String key,
  int? prompt,
  int depth,
  String description,
  String type,
  String? model,
  double usd,
  int calls,
  double first,
  double last,
  double active,
});

typedef _Prompt = ({int index, double ts, String text});

T _or<T extends Object>(T? value, T other) =>
    value == null || value == '' ? other : value;

class _Session {
  new(Database db, this.main)
    : sessions = {
        for (final row in db.select(
          'SELECT key, cwd, agent_type, description, spawn_tool_use_id,'
          ' agent_model, first_ts, last_ts, final_tag'
          ' FROM sessions WHERE main_key = ?',
          [main],
        ))
          row['key'] as String: row,
      },
      prompts = [
        for (final row in db.select(
          'SELECT idx, ts, text FROM prompts WHERE key = ? ORDER BY idx',
          [main],
        ))
          (
            index: row['idx'] as int,
            ts: row['ts'] as double,
            text: row['text'] as String,
          ),
      ] {
    final keys = pythonJsonEncode([...sessions.keys]);
    for (final row in db.select(
      'SELECT key, tool_use_id, agent_id, prompt_idx, description,'
      ' subagent_type FROM agent_calls WHERE key IN'
      ' (SELECT value FROM json_each(?))',
      [keys],
    )) {
      calls.add((
        key: row['key'] as String,
        toolUseId: row['tool_use_id'] as String,
        agentId: row['agent_id'] as String,
        prompt: row['prompt_idx'] as int,
        description: row['description'] as String,
        type: row['subagent_type'] as String,
      ));
    }
    for (final row in db.select(
      'SELECT key, start, end FROM activity WHERE key IN'
      ' (SELECT value FROM json_each(?))',
      [keys],
    )) {
      spans.putIfAbsent(row['key'] as String, () => []).add((
        row['start'] as double,
        row['end'] as double,
      ));
    }
    for (final row in db.select(
      'SELECT key, prompt_idx, usd, model FROM turns WHERE main_key = ?',
      [main],
    )) {
      final key = row['key'] as String;
      final usd = row['usd'] as double;
      _add(this.usd, key, usd);
      turns.update(key, (n) => n + 1, ifAbsent: () => 1);
      _add(models.putIfAbsent(key, () => {}), row['model'] as String, usd);
      if (key != main) continue;
      final prompt = row['prompt_idx'] as int;
      _add(ownUsd, prompt, usd);
      ownTurns.update(prompt, (n) => n + 1, ifAbsent: () => 1);
    }
  }

  final String main;
  final Map<String, Row> sessions;
  final List<_Prompt> prompts;
  final List<_Call> calls = [];
  final Map<String, List<Span>> spans = {};
  final Map<String, double> usd = {};
  final Map<String, int> turns = {};
  final Map<String, Map<String, double>> models = {};
  final Map<int, double> ownUsd = {};
  final Map<int, int> ownTurns = {};

  late final List<Span> allSpans = [...spans.values.expand((list) => list)];

  _Call? _spawn(String sub) {
    final toolUseId = sessions[sub]!['spawn_tool_use_id'] as String? ?? '';
    final agentId = sub.substring(
      sub.lastIndexOf('/agent-') < 0
          ? 0
          : sub.lastIndexOf('/agent-') + '/agent-'.length,
    );
    for (final call in calls) {
      if (toolUseId.isNotEmpty && call.toolUseId == toolUseId) return call;
      if (call.agentId == agentId) return call;
    }
    return null;
  }

  _Sub _sub(String key, Row row) {
    final first = _spawn(key);
    var call = first;
    var depth = 1;
    while (call != null && call.key != main && depth < _maxDepth) {
      call = sessions.containsKey(call.key) ? _spawn(call.key) : null;
      depth++;
    }
    final spent = models[key];
    return (
      key: key,
      prompt: call?.prompt,
      depth: depth,
      description: _or(
        row['description'] as String?,
        _or(first?.description, key),
      ),
      type: _or(row['agent_type'] as String?, _or(first?.type, 'unknown')),
      model: spent == null
          ? row['agent_model'] as String?
          : minBy(spent.entries, (entry) => -entry.value).key,
      usd: usd[key] ?? 0,
      calls: turns[key] ?? 0,
      first: row['first_ts'] as double,
      last: row['last_ts'] as double,
      active: measure(spans[key] ?? const []),
    );
  }

  late final List<_Sub> subs = [
    for (final MapEntry(:key, value: row) in sessions.entries)
      if (key != main) _sub(key, row),
  ];
}

void _add<K>(Map<K, double> sums, K key, double usd) =>
    sums[key] = (sums[key] ?? 0) + usd;

/// Builds the summary rows of the main session [main] again.
void refreshSummary(Database db, String main) {
  final state = _Session(db, main);
  db
    ..execute('DELETE FROM subagent_link WHERE main_key = ?', [main])
    ..execute('DELETE FROM prompt_summary WHERE key = ?', [main])
    ..execute('DELETE FROM session_summary WHERE key = ?', [main]);
  if (state.sessions.isEmpty) return;
  final _Session(:subs, :sessions, :prompts) = state;
  insertAll(db, 'subagent_link', [
    for (final sub in subs)
      [
        ...[sub.key, main, sub.prompt, sub.depth, sub.description, sub.type],
        ...[sub.model, sub.usd, sub.calls, sub.first, sub.last],
        ...[sub.last - sub.first, sub.active],
      ],
  ]);
  final starts = [
    for (final row in sessions.values)
      if (row['first_ts'] case final double ts when ts != 0) ts,
  ];
  final first = starts.isEmpty ? 0.0 : starts.reduce(min);
  final last = sessions.values
      .map((row) => row['last_ts'] as double)
      .reduce(max);
  _writePrompts(db, state, last);
  final own = sessions[main];
  final usdMain = state.usd[main] ?? 0;
  final usdSub = pythonSum([for (final sub in subs) sub.usd]);
  final models = <String, double>{};
  for (final spent in state.models.values) {
    spent.forEach((model, usd) => _add(models, model, usd));
  }
  insertAll(db, 'session_summary', [
    [
      main,
      (own ?? sessions.values.first)['cwd'],
      prompts.firstOrNull?.text ?? subs.firstOrNull?.description ?? '',
      ...[first, last, last - first, measure(state.allSpans)],
      ...[usdMain + usdSub, usdMain, usdSub],
      state.turns.values.fold<int>(0, (a, b) => a + b),
      ...[prompts.length, subs.length, pythonJsonEncode(models)],
      own?['final_tag'],
    ],
  ]);
}

/// One row for each prompt, and one for what came before the first.
void _writePrompts(Database db, _Session state, double last) {
  final fromSubs = <int, double>{};
  for (final sub in state.subs) {
    if (sub.prompt case final prompt?) _add(fromSubs, prompt, sub.usd);
  }
  final hasEarly = (state.ownUsd[-1] ?? 0) != 0 || (fromSubs[-1] ?? 0) != 0;
  final prompts = [
    if (hasEarly)
      (
        index: -1,
        ts: state.allSpans.isEmpty
            ? 0.0
            : state.allSpans.map((span) => span.$1).reduce(min),
        text: '(before the first prompt)',
      ),
    ...state.prompts,
  ];
  insertAll(db, 'prompt_summary', [
    for (final (at, prompt) in prompts.indexed)
      () {
        final (:index, :ts, :text) = prompt;
        final end = at + 1 < prompts.length ? prompts[at + 1].ts : last + 1;
        return [
          ...[state.main, index, ts, text],
          ...[state.ownUsd[index] ?? 0.0, fromSubs[index] ?? 0.0],
          measure(state.allSpans, low: ts, high: end),
          min(end, last) - ts,
          state.ownTurns[index] ?? 0,
        ];
      }(),
  ]);
}

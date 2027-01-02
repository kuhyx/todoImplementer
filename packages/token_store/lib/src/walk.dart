/// Reads one transcript into the rows that the store keeps of it.
library;

import 'dart:io';
import 'dart:math';

import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/active.dart';
import 'package:token_store/src/carry.dart';
import 'package:token_store/src/detail.dart';
import 'package:token_store/src/files.dart';
import 'package:token_store/src/prices.dart';
import 'package:token_store/src/record.dart';
import 'package:token_store/src/rows.dart';

/// What a call of the API without a tool counts as.
const String kNoTool = '(no tool)';

const Set<String> _agentTools = {'Agent', 'Task'};

/// Reads the transcript at [path] below [root]; null when it is gone.
FileFacts? walkFile(String path, String root, PriceBook book) {
  if (!File(path).existsSync()) return null;
  final steps = PythonPath(path).parts;
  final stem = PythonPath(path).stem;
  final isAgent = steps[steps.length - 2] == 'subagents';
  final parent = isAgent ? steps[steps.length - 3] : null;
  final facts = FileFacts(
    isAgent ? '$parent/$stem' : stem,
    parent ?? stem,
    parent: parent,
    meta: isAgent ? agentMeta(path, root) : const {},
  );
  final walker = _Walker(facts, book);
  try {
    readLines(path).forEach(walker.record);
  } on PathNotFoundException {
    return null;
  }
  return walker.finish();
}

/// A tool call that waits for its result.
typedef _Use = ({Json block, double ts});

class _Walker {
  new(this.facts, this.book);

  final FileFacts facts;
  final PriceBook book;
  int _prompt = -1;
  double _ts = 0;
  final List<double> _stamps = [];
  final Map<String, _Use> _waiting = {};
  final Map<String, List<String>> _names = {};
  final Map<(int, String), ToolRow> _tools = {};
  final CarryTracker _carry = CarryTracker();
  final Detail _detail = Detail();
  final TurnMerger _merger = TurnMerger();
  String _lastText = '';

  ToolRow _tool(String name) =>
      _tools.putIfAbsent((_prompt, name), () => ToolRow(_prompt, name));

  void _release(Turn? turn) {
    if (turn == null) return;
    final usd = book.priceOf(turn.model, turn.usage);
    facts.turns.add((
      ts: turn.ts == 0 ? _ts : turn.ts,
      model: turn.model,
      usd: usd,
      context: turn.context,
      prompt: _prompt,
      usage: turn.usage,
    ));
    _carry.turn(turn.model, turn.context);
    _detail.turn(turn, usd, _prompt);
    final names = _names.remove(turn.messageId) ?? const [kNoTool];
    for (final name in names) {
      _tool(name).usd += usd / names.length;
    }
  }

  void record(Json record) {
    final stamp = stampOf(record);
    if (stamp != null) _stamps.add(_ts = stamp);
    if (record['cwd'] case final String cwd) facts.cwd ??= cwd;
    String? text;
    if (record['type'] == 'user') {
      _release(_merger.flush());
      text = promptText(record);
      if (text != null && facts.parent == null) {
        _prompt++;
        final id = textOr(record['promptId']);
        facts.prompts.add((index: _prompt, ts: _ts, id: id, text: text));
      }
    }
    _detail.record(record, _ts, _prompt, isPrompt: text != null);
    for (final block in blocksOf(record)) {
      switch (block['type']) {
        case 'tool_use':
          _use(record, block);
        case 'tool_result':
          _result(record, block);
        case 'text' when record['type'] == 'assistant':
          _lastText = textOr(block['text']);
      }
    }
    final turn = Turn.of(record);
    if (turn != null) _release(_merger.push(turn));
  }

  void _use(Json record, Json block) {
    _waiting[textOr(block['id'])] = (block: block, ts: _ts);
    final message = textOr(objectOf(record['message'])?['id']);
    _names.putIfAbsent(message, () => []).add(textOr(block['name'], 'unknown'));
    _detail.use(record, block, _ts, _prompt);
  }

  void _result(Json record, Json block) {
    final id = textOr(block['tool_use_id']);
    final use = _waiting.remove(id);
    if (use == null) return;
    _detail.result(block, _ts);
    final input = objectOf(use.block['input']) ?? const {};
    final name = textOr(use.block['name'], 'unknown');
    final tokens = resultTokens(block, input['file_path']);
    final row = _tool(name)
      ..calls += 1
      ..resultTokens += tokens;
    _carry.result(row.cost, tokens);
    final text = textOf(block['content']);
    if (_agentTools.contains(name)) {
      _agentCall(record, block, id, use, input);
    } else if (name == 'SendMessage') {
      facts.messages.add((_ts, textOr(input['to'])));
    }
    final command = input['command'];
    if (isCommit(command)) {
      // Most commits run through finish_auto.sh and show no hash: git says it
      // later.
      final found = commitShas(text);
      final repo = repoHint(pythonStrOf(command), facts.cwd);
      for (final sha in found.isEmpty ? const [''] : found) {
        facts.commits.add((
          prompt: _prompt,
          ts: use.ts,
          endTs: _ts,
          sha: sha,
          repo: repo,
        ));
      }
    }
    final table = leverTable(text);
    if (table != null) facts.leverTables.add((_ts, table));
  }

  void _agentCall(Json record, Json block, String id, _Use use, Json input) {
    final result = objectOf(record['toolUseResult']) ?? const {};
    facts.agentCalls.add((
      toolUseId: id,
      agentId: textOr(result['agentId']),
      prompt: _prompt,
      ts: use.ts,
      description: textOr(input['description']),
      subagentType: textOr(input['subagent_type']),
      model: textOr(input['model']),
      resultTs: _ts,
      status: pythonTruthOf(block['is_error'])
          ? 'error'
          : textOr(result['status']),
    ));
  }

  FileFacts finish() {
    _release(_merger.flush());
    _carry.settle(book);
    _detail.finish(book, facts);
    if (_stamps.isNotEmpty) {
      facts.span = (_stamps.reduce(min), _stamps.reduce(max));
    }
    return facts
      ..tools = [..._tools.values]
      ..activity = intervals(_stamps)
      ..finalTag = finalTag(_lastText);
  }
}

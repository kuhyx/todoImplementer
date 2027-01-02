/// Collects the calls, the marks and the facts of each call of the API while a
/// file is read.
library;

import 'dart:math';

import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/carry.dart';
import 'package:token_store/src/classify.dart';
import 'package:token_store/src/hooks.dart';
import 'package:token_store/src/marks.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/prices.dart';
import 'package:token_store/src/record.dart';
import 'package:token_store/src/rows.dart';

/// What a cache write of one call costs on average, as a multiple of input.
double writeMultiplier(Map<String, int> usage) {
  final total = usage['cache_creation_input_tokens'] ?? 0;
  if (total == 0) return kWrite5m;
  final oneHour = min(usage[kCache1h] ?? 0, total);
  return (oneHour * kWrite1h + (total - oneHour) * kWrite5m) / total;
}

/// The output of one message that can be seen, over all its records.
class _Output {
  new(this.latency);

  final double latency;
  int _text = 0;
  int _tool = 0;
  bool _isThinking = false;

  void add(Json block) {
    switch (block['type']) {
      case 'text':
        _text += lengthOf(textOr(block['text']));
      case 'tool_use':
        final input = block['input'];
        _tool += pythonTruthOf(input) ? pythonJsonEncode(input).length : 2;
      case 'thinking' || 'redacted_thinking':
        _isThinking = true;
    }
  }

  /// The parts that make up [output] tokens. What can be seen is estimated by
  /// its length, the rest is thinking, whose text Claude Code does not keep.
  /// Without thinking, or with more to see than the bill says, the estimates
  /// shrink or grow to fit.
  ({int text, int tool, int thinking}) split(int output) {
    final text = _text ~/ kCharsPerToken;
    final tool = _tool ~/ kCharsPerToken;
    final visible = text + tool;
    if (visible == 0) {
      return _isThinking
          ? (text: 0, tool: 0, thinking: output)
          : (text: output, tool: 0, thinking: 0);
    }
    if (visible > output || !_isThinking) {
      final part = roundHalfEven(output * text / visible);
      return (text: part, tool: output - part, thinking: 0);
    }
    return (text: text, tool: tool, thinking: output - visible);
  }
}

/// The details of one file.
class Detail {
  final List<CallRow> _calls = [];
  final List<MarkRow> _marks = [];
  final List<TurnDetail> _turns = [];
  final CarryTracker _tracker = CarryTracker();
  final Map<String, CallRow> _waiting = {};
  final Map<String, _Output> _outputs = {};
  final Hooks _hooks = Hooks();
  double _lastTs = 0;
  String _model = '';

  void _mark(Found found, double ts, int prompt) {
    final row = MarkRow(
      (prompt: prompt, ts: ts, model: _model),
      found.kind,
      found.name,
      detail: found.detail,
      count: found.count,
      tokens: found.tokens,
      extra: found.extra,
      durationMs: found.durationMs,
    );
    _marks.add(row);
    if (row.tokens != 0 && !kNotInContext.contains(found.kind)) {
      _tracker.result(row.cost, row.tokens);
    }
    _hooks.track(row, found);
  }

  /// Takes one record, after a prompt in it was opened.
  void record(Json record, double ts, int prompt, {required bool isPrompt}) {
    if (record['type'] == 'assistant') {
      _assistant(record, ts, prompt);
    } else if (isPrompt) {
      _hooks.promptOpened();
    }
    _lastTs = ts;
    for (final found in marksOf(record)) {
      _mark(found, ts, prompt);
    }
  }

  void _assistant(Json record, double ts, int prompt) {
    final message = objectOf(record['message']) ?? const {};
    if (pythonTruthOf(record['isApiErrorMessage'])) {
      final text = textOr(record['apiError'], textOf(message['content']));
      final found = Found(
        'api_error',
        textOr(record['error'], 'unknown'),
        detail: firstOf(text, kTargetChars),
      );
      _mark(found, ts, prompt);
      return;
    }
    final output = _outputs.putIfAbsent(
      textOr(message['id']),
      () => _Output(max(0, ts - (_lastTs == 0 ? ts : _lastTs))),
    );
    blocksOf(record).forEach(output.add);
  }

  /// Opens the row of a tool call.
  void use(Json record, Json block, double ts, int prompt) {
    final message = objectOf(record['message']) ?? const {};
    final input = objectOf(block['input']) ?? const {};
    final name = textOr(block['name'], 'unknown');
    final row = CallRow(
      (prompt: prompt, ts: ts, model: textOr(message['model'], _model)),
      name: name,
      family: familyOf(name, input),
      target: targetOf(name, input),
      signature: signatureOf(name, input),
      messageId: textOr(message['id']),
    );
    _waiting[textOr(block['id'])] = row;
    _calls.add(row);
  }

  /// Closes the call that the result in [block] answers.
  void result(Json block, double ts) {
    final row = _waiting.remove(textOr(block['tool_use_id']));
    if (row == null) return;
    final content = block['content'];
    final (images, rest) = splitImages(content);
    row
      ..endTs = ts
      ..images = images
      ..resultTokens = images * kImageTokens + rest.length ~/ kCharsPerToken;
    if (pythonTruthOf(block['is_error'])) {
      row.errorKind = errorKindOf(textOf(content));
    }
    _tracker.result(row.cost, row.resultTokens);
  }

  /// Takes a call of the API with its price.
  void turn(Turn turn, double usd, int prompt) {
    final usage = turn.usage;
    _model = turn.model;
    _tracker.turn(turn.model, turn.context, writeMultiplier(usage));
    _hooks.turn(usd, turn.ts);
    final output = _outputs.remove(turn.messageId) ?? _Output(0);
    final (:text, :tool, :thinking) = output.split(usage['output_tokens'] ?? 0);
    final oneHour = usage[kCache1h] ?? 0;
    _turns.add((
      where: (prompt: prompt, ts: turn.ts, model: turn.model),
      latency: output.latency,
      written1h: oneHour,
      written5m: (usage['cache_creation_input_tokens'] ?? 0) - oneHour,
      text: text,
      tool: tool,
      thinking: thinking,
      toolCalls: turn.toolCalls,
    ));
  }

  /// Prices all and gives it to [facts].
  void finish(PriceBook book, FileFacts facts) {
    _tracker.settle(book);
    final perMessage = <String, int>{};
    for (final call in _calls) {
      perMessage.update(call.messageId, (n) => n + 1, ifAbsent: () => 1);
    }
    for (final call in _calls) {
      call.batch = perMessage[call.messageId]!;
    }
    _hooks.resolve();
    facts
      ..calls = _calls
      ..marks = mergeMarks(_marks, _turns.firstOrNull?.where.model ?? '')
      ..turnDetails = _turns;
  }
}

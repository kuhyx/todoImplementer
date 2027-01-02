/// Reads one transcript for the audit.
/// Python: `tokens/audit/parse.py`, `session_cache.py` and `discover.py`.
library;

import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/audit/cache.dart';
import 'package:token_store/src/audit/model.dart';
import 'package:token_store/src/audit/records.dart';
import 'package:token_store/src/files.dart';
import 'package:token_store/src/record.dart';

const String _kind = 'session';

// What a window cut off. Python shares the other kind, and would take a part
// for the whole.
const String _cutKind = 'session-cut';

// Another number when the same file reads as something else.
const String _parser = '2';
const int _labelLength = 60;

AuditCall? _callOf(Json block, Map<String, Json> waiting) {
  if (block['type'] == 'tool_use') {
    if (block['id'] case final String id) waiting[id] = block;
    return null;
  }
  if (block['type'] != 'tool_result') return null;
  final use = waiting.remove(block['tool_use_id'] ?? '');
  if (use == null) return null;
  final input = objectOf(use['input']) ?? const {};
  String? named(String key) => switch (input[key]) {
    final String value => value,
    _ => null,
  };
  return AuditCall(
    textOr(use['name'], 'unknown'),
    resultTokens(block, input['file_path']),
    path: named('file_path'),
    skill: named('skill'),
    isCommit: isCommit(input['command']),
  );
}

/// The turns and calls in the transcript at [path] that are in [window], in
/// their order. [bounds] sees every record.
List<Object> eventsOf(String path, {Window? window, Bounds? bounds}) {
  final events = <Object>[];
  final uses = <String, Json>{};
  final merger = TurnMerger();
  // A tool runs while the message still comes in, so its result can be between
  // two blocks of one message.
  final results = <AuditCall>[];
  for (final record in readLines(path)) {
    final stamp = stampOf(record);
    bounds?.see(stamp);
    if (!isInWindow(stamp, window)) continue;
    for (final block in blocksOf(record)) {
      if (_callOf(block, uses) case final call?) results.add(call);
    }
    final turn = Turn.of(record);
    final done = turn == null ? null : merger.push(turn);
    if (done != null) events.add(done);
    if (done != null || !merger.isHolding) {
      events.addAll(results);
      results.clear();
    }
  }
  if (merger.flush() case final last?) events.add(last);
  return events..addAll(results);
}

/// The first line that somebody wrote in [record], as a label.
String? _promptLabel(Json record) {
  if (record['type'] != 'user') return null;
  final text = switch (objectOf(record['message'])?['content']) {
    final String content => content,
    final List<Object?> blocks => textOr(
      blocks
          .whereType<Json>()
          .where((block) => block['type'] == 'text')
          .firstOrNull?['text'],
    ),
    _ => '',
  };
  for (final line in pythonSplitLines(text.replaceAll(wrapper, ''))) {
    final label = pythonStrip(line);
    if (label.isEmpty) continue;
    return lengthOf(label) <= _labelLength
        ? label
        : '${firstOf(label, _labelLength - 1)}…';
  }
  return null;
}

/// The session of the transcript at [path] below [root], with its labels.
AuditSession _session(
  String path,
  String root,
  List<Turn> turns,
  List<AuditCall> calls,
  double imageCost,
) {
  final steps = PythonPath(path).parts;
  final stem = PythonPath(path).stem;
  final isAgent = steps[steps.length - 2] == 'subagents';
  final meta = isAgent ? agentMeta(path, root) : const <String, Object?>{};
  return AuditSession(
    stem,
    path,
    cwd: firstRecord(path, (record) {
      final cwd = record['cwd'];
      return cwd is String ? cwd : null;
    }),
    turns: turns,
    calls: calls,
    parentId: isAgent ? steps[steps.length - 3] : null,
    agentType: isAgent ? textOr(meta['agentType'], 'unknown') : null,
    description: !isAgent
        ? null
        : pythonTruthOf(meta['description'])
        ? pythonStrOf(meta['description'])
        : firstRecord(path, _promptLabel) ?? '(no label) $stem',
    imageCost: imageCost,
  );
}

Json _dump(AuditSession session, Bounds bounds) => {
  'low': bounds.low,
  'high': bounds.high,
  'image_cost': session.imageCost,
  'turns': [
    for (final turn in session.turns)
      [
        ...[turn.usage, turn.context, turn.model, turn.isSidechain],
        ...[turn.messageId, turn.toolCalls, turn.ts],
      ],
  ],
  'tools': [
    for (final call in session.calls)
      [call.name, call.resultTokens, call.path, call.skill, call.isCommit],
  ],
};

Turn _turnOf(Object? row) {
  final [usage, context, model, isSidechain, id, calls, ts] =
      row! as List<Object?>;
  return Turn(
    usage: (usage! as Json).cast<String, int>(),
    context: context! as int,
    model: model! as String,
    isSidechain: isSidechain! as bool,
    messageId: id! as String,
    toolCalls: calls! as int,
    ts: (ts! as num).toDouble(),
  );
}

AuditCall _toolOf(Object? row) {
  final [name, tokens, path, skill, isCommit] = row! as List<Object?>;
  return AuditCall(
    name! as String,
    tokens! as int,
    path: path as String?,
    skill: skill as String?,
    isCommit: isCommit! as bool,
  );
}

double? _seconds(Object? value) => (value as num?)?.toDouble();

/// What the cache has of [file] for [window]; null when it must be read.
Json? _held(MarkedFile file, Window window, AuditCache cache) {
  for (final kind in const [_kind, _cutKind]) {
    if (cache.load(kind, file, _parser) case final Json data) {
      final cut = Bounds(
        _seconds(data['low']),
        _seconds(data['high']),
      ).cutBy(window);
      final [from, to] = data['cut'] as List<Object?>? ?? const [null, null];
      if (cut == (_seconds(from), _seconds(to))) return data;
    }
  }
  return null;
}

/// What [file] below [root] has in [window], kept in [cache]: the next audit
/// with the same start, or a run that goes on, reads only what changed.
AuditSession readSession(
  MarkedFile file,
  String root,
  Window window,
  AuditCache cache,
) {
  if (_held(file, window, cache) case final data?) {
    return _session(
      file.path,
      root,
      [for (final row in data['turns']! as List<Object?>) _turnOf(row)],
      [for (final row in data['tools']! as List<Object?>) _toolOf(row)],
      _seconds(data['image_cost'])!,
    );
  }
  final bounds = Bounds();
  final events = eventsOf(file.path, window: window, bounds: bounds);
  final session = _session(
    file.path,
    root,
    events.whereType<Turn>().toList(),
    events.whereType<AuditCall>().toList(),
    imageCostOf(events),
  );
  final (from, to) = bounds.cutBy(window);
  final isWhole = from == null && to == null;
  cache.store(isWhole ? _kind : _cutKind, file, {
    ..._dump(session, bounds),
    if (!isWhole) 'cut': [from, to],
  }, _parser);
  return session;
}

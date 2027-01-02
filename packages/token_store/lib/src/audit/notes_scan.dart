/// What a session says about the notes that it worked on.
/// Python: `tokens/audit/notes_scan.py`.
///
/// Only what somebody typed and the calls of tools count. A result never does:
/// a session that reads `BACKLOG.md` names dozens of notes.
library;

import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/audit/cache.dart';
import 'package:token_store/src/files.dart';
import 'package:token_store/src/pool.dart';
import 'package:token_store/src/record.dart';

const String _folder = '.claude/handoff/';
const int _pool = 200;

final RegExp _claim = pythonRegExp(
  r'''note_claim\.sh\s+["']?([0-9A-Fa-f][0-9A-Fa-f-]{7,35})''',
);
final RegExp _image = pythonRegExp('todo-images/([0-9a-f]{8}-[0-9a-f-]{27})/');
final RegExp _handoff = pythonRegExp(
  r'\s*(?:implement|continue)\s+(\S+)',
  ignoreCase: true,
);
final RegExp _wrapped = pythonRegExp(
  r'<(system-reminder|command-[\w-]+|local-command[\w-]*)[^>]*>.*?</\1>',
  dotAll: true,
);
final RegExp _paste = pythonRegExp('</?pasted_content[^>]*>');
final RegExp _created = pythonRegExp(
  r'''(?:(?<![>&\d])>(?!>)|\btee\s+(?!-a))\s*["']?(\S+)''',
);

/// What one main session tells.
class Facts {
  /// Starts with nothing, or with what is known.
  new({
    this.start = 0,
    this.firstPrompt = '',
    this.handoff,
    List<String>? claims,
    List<String>? images,
    Map<String, double>? created,
  }) : claims = claims ?? [],
       images = images ?? [],
       created = created ?? {};

  factory _of(Json data) => Facts(
    start: (data['start']! as num).toDouble(),
    firstPrompt: data['first_prompt']! as String,
    handoff: data['handoff'] as String?,
    claims: (data['claims']! as List<Object?>).cast(),
    images: (data['images']! as List<Object?>).cast(),
    created: {
      for (final MapEntry(:key, :value) in (data['creates']! as Json).entries)
        key: (value! as num).toDouble(),
    },
  );

  /// The first date; 0 without one.
  double start;

  /// What somebody typed first.
  String firstPrompt;

  /// The handoff that it goes on with, below the folder of the handoffs.
  String? handoff;

  /// The ids that it claimed.
  final List<String> claims;

  /// The notes whose pictures a prompt names.
  final List<String> images;

  /// The handoffs that it wrote, and when.
  final Map<String, double> created;

  Json get _json => {
    'start': start,
    'first_prompt': firstPrompt,
    'handoff': handoff,
    'claims': claims,
    'images': images,
    'creates': created,
  };
}

/// The part of the path [raw] below the folder of the handoffs; null when it
/// is not in it.
String? handoffName(String raw) {
  final path = raw.replaceAll(RegExp(r'''^["'`]+|["'`]+$'''), '');
  final at = path.indexOf(_folder);
  if (at < 0) return null;
  final name = path
      .substring(at + _folder.length)
      .replaceFirst(RegExp(r'[.,;)]+$'), '');
  return name.isEmpty ? null : name;
}

String _typed(Json record) {
  if (record['type'] != 'user') return '';
  if (pythonTruthOf(record['isSidechain']) || pythonTruthOf(record['isMeta'])) {
    return '';
  }
  final content = objectOf(record['message'])?['content'];
  if (content is List<Object?> &&
      content.whereType<Json>().any((b) => b['type'] == 'tool_result')) {
    return '';
  }
  final text = pythonStrip(
    textOf(content).replaceAll(_wrapped, '').replaceAll(_paste, ''),
  );
  return text.startsWith('Caveat:') ? '' : text;
}

void _addPrompt(Facts facts, Json record) {
  final text = _typed(record);
  if (text.isEmpty) return;
  facts.images.addAll([
    for (final match in _image.allMatches(text))
      if (!facts.images.contains(match[1])) match[1]!,
  ]);
  if (facts.firstPrompt.isNotEmpty) return;
  facts.firstPrompt = text;
  final named = _handoff.matchAsPrefix(text)?[1];
  facts.handoff = named == null ? null : handoffName(named);
}

Iterable<String> _createdBy(Object? tool, Json input) sync* {
  if (tool == 'Write') {
    if (input['file_path'] case final String path) yield path;
  } else if (tool == 'Bash') {
    final command = input['command'];
    if (command is! String || !command.contains(_folder)) return;
    yield* _created.allMatches(command).map((match) => match[1]!);
  }
}

void _addCalls(Facts facts, Json record, {required bool isMain}) {
  if (record['type'] != 'assistant') return;
  for (final block in blocksOf(record)) {
    if (block['type'] != 'tool_use') continue;
    final input = objectOf(block['input']) ?? const {};
    if (isMain && block['name'] == 'Bash') {
      facts.claims.addAll([
        for (final match in _claim.allMatches(textOr(input['command'])))
          match[1]!,
      ]);
    }
    for (final raw in _createdBy(block['name'], input)) {
      final name = handoffName(raw);
      if (name != null) facts.created[name] ??= stampOf(record) ?? 0;
    }
  }
}

bool _isWanted(String line) => line.contains('"tool_use"')
    ? line.contains('note_claim') || line.contains(_folder)
    : line.contains('"type":"user"') && !line.contains('"tool_result"');

/// Reads the transcript at [path]; of a subagent only what it created counts.
Facts readFacts(String path, {bool isMain = true}) {
  final facts = Facts();
  final text = utf8.decode(File(path).readAsBytesSync(), allowMalformed: true);
  for (final line in LineSplitter.split(text)) {
    if (facts.start == 0 && line.contains('"timestamp"')) {
      facts.start = stampOf(loadLine(line) ?? const {}) ?? 0;
    }
    if (!_isWanted(line)) continue;
    final record = loadLine(line) ?? const {};
    _addCalls(facts, record, isMain: isMain);
    if (isMain) _addPrompt(facts, record);
  }
  return facts;
}

Facts _facts(MarkedFile file, AuditCache cache, {required bool isMain}) {
  final kind = isMain ? 'facts' : 'facts-sub';
  if (cache.load(kind, file) case final Json held) return Facts._of(held);
  final found = readFacts(file.path, isMain: isMain);
  cache.store(kind, file, found._json);
  return found;
}

/// The facts of each main session, with the path of its transcript. What its
/// subagents created is its own.
Future<Map<String, ({String path, Facts facts})>> factsOf(
  Map<String, FileMark> files,
  AuditCache cache,
) async {
  bool isMain(String path) => !path.contains('/subagents/');
  final sorted = [
    for (final MapEntry(:key, :value) in files.entries)
      (path: key, mark: value),
  ]..sort((a, b) => PythonPath(a.path).compareTo(PythonPath(b.path)));
  final ordered = <MarkedFile>[
    ...sorted.where((file) => isMain(file.path)),
    ...sorted.where((file) => !isMain(file.path)),
  ];
  final found = <String, ({String path, Facts facts})>{};
  var at = 0;
  await for (final facts in _readAll(ordered, cache)) {
    final path = ordered[at++].path;
    if (isMain(path)) {
      found[PythonPath(path).stem] = (path: path, facts: facts);
      continue;
    }
    final parent = found[PythonPath(path).parent.parent.name]?.facts;
    if (parent == null) continue;
    for (final MapEntry(:key, :value) in facts.created.entries) {
      parent.created[key] = min(value, parent.created[key] ?? value);
    }
  }
  return found;
}

Stream<Facts> _readAll(List<MarkedFile> files, AuditCache cache) => mapAside(
  files,
  (file) => _facts(file, cache, isMain: !file.path.contains('/subagents/')),
  pool: _pool,
  until: cache.until,
);

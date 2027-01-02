/// Finds files and reads them as Python does.
library;

import 'dart:convert';
import 'dart:io';

import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/record.dart';

/// What the store knows a file by: its size and when it changed, in seconds.
typedef FileStamp = ({int size, double changed});

/// The names in [folder]; none when it cannot be read.
List<String> namesIn(String folder) {
  try {
    final names = [
      for (final entry in Directory(folder).listSync(followLinks: false))
        entry.path.substring(entry.path.lastIndexOf('/') + 1),
    ];
    return names..sort(compareByCodePoint);
  } on FileSystemException {
    return const [];
  }
}

/// The object in the file at [path]; null when there is none.
Json? readObject(String path) {
  final text = pythonReadText(path);
  return text == null ? null : loadLine(text);
}

/// The objects in the lines of the file at [path]; a broken line is left out.
Iterable<Json> readLines(String path) sync* {
  final file = File(path);
  if (!file.existsSync()) return;
  final text = utf8.decode(file.readAsBytesSync(), allowMalformed: true);
  for (final line in LineSplitter.split(text)) {
    final row = loadLine(line);
    if (row != null) yield row;
  }
}

/// When [path] changed, in seconds, as Python's `st_mtime`; null without it.
///
/// Dart's own rounds to a microsecond, and the store compares for equality.
double? changedAt(String path) {
  final out = Process.runSync('stat', ['-L', '-c', '%.9Y', path]);
  return out.exitCode == 0 ? _seconds('${out.stdout}'.trim()) : null;
}

double _seconds(String text) {
  final dot = text.indexOf('.');
  if (dot < 0) return double.parse(text);
  final part = text.substring(dot + 1).padRight(9, '0').substring(0, 9);
  return int.parse(text.substring(0, dot)).toDouble() + 1e-9 * int.parse(part);
}

/// The transcripts under [root]: `PROJECT/SESSION.jsonl` and
/// `PROJECT/SESSION/subagents/agent-ID.jsonl`.
Future<Map<String, FileStamp>> findTranscripts(String root) async {
  if (!Directory(root).existsSync()) return const {};
  final found = await Process.run(
    'find',
    [
      ...['-L', '.', '-mindepth', '2', '-maxdepth', '4'],
      ...['-path', './*/*/*', '-type', 'd', '!', '-name', 'subagents'],
      ...['-prune', '-o', '-type', 'f', '-name', '*.jsonl'],
      ...['-printf', r'%s %T@ %P\0'],
    ],
    workingDirectory: root,
    stdoutEncoding: const Utf8Codec(allowMalformed: true),
  );
  final out = <String, FileStamp>{};
  for (final line in '${found.stdout}'.split('\x00')) {
    final parts = line.split(' ');
    if (parts.length < 3) continue;
    final path = parts.sublist(2).join(' ');
    final steps = path.split('/');
    final isAgent =
        steps.length == 4 &&
        steps[2] == 'subagents' &&
        steps[3].startsWith('agent-');
    if (steps.length != 2 && !isAgent) continue;
    out['$root/$path'] = (
      size: int.parse(parts[0]),
      changed: _seconds(parts[1]),
    );
  }
  return out;
}

/// What Claude Code wrote about the subagent of the transcript at [path].
///
/// A background agent outlives `/clear`: the rest of its transcript is in the
/// new session, without the description. Another copy of it has that.
Json agentMeta(String path, String root) {
  final own = readObject(_metaOf(path)) ?? const {};
  if (pythonTruthOf(own['description'])) return own;
  final name = baseName(_metaOf(path));
  for (final project in namesIn(root)) {
    for (final session in namesIn('$root/$project')) {
      final other = '$root/$project/$session/subagents/$name';
      if (!File(other).existsSync()) continue;
      final borrowed = readObject(other) ?? const {};
      if (!pythonTruthOf(borrowed['description'])) continue;
      return {
        ...borrowed,
        for (final MapEntry(:key, :value) in own.entries)
          if (pythonTruthOf(value)) key: value,
      };
    }
  }
  return own;
}

String _metaOf(String path) =>
    '${path.substring(0, path.length - '.jsonl'.length)}.meta.json';

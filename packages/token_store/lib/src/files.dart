/// Finds files and reads them as Python does.
library;

import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/record.dart';

/// What the store knows a file by: its size and when it changed, in seconds.
typedef FileStamp = ({int size, double changed});

/// The same with the nanoseconds, as the cache of the audit has it.
typedef FileMark = ({int size, int nanos});

const int _billion = 1000000000;

/// [nanos] as Python's `st_mtime`.
double changedOf(int nanos) =>
    (nanos ~/ _billion).toDouble() + 1e-9 * (nanos % _billion);

int _nanosOf(String text) {
  final [whole, ...rest] = text.split('.');
  final part = (rest.firstOrNull ?? '').padRight(9, '0').substring(0, 9);
  return int.parse(whole) * _billion + int.parse(part);
}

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

/// The first thing that [find] gives for a record of the file at [path]; the
/// file is read only that far. Null without one.
T? firstRecord<T extends Object>(String path, T? Function(Json record) find) {
  final RandomAccessFile file;
  try {
    file = File(path).openSync();
  } on FileSystemException {
    return null;
  }
  T? found(List<int> line) {
    final record = loadLine(utf8.decode(line, allowMalformed: true));
    return record == null ? null : find(record);
  }

  try {
    final held = BytesBuilder();
    while (true) {
      final part = file.readSync(1 << 16);
      if (part.isEmpty) return found(held.takeBytes());
      var from = 0;
      for (var at = part.indexOf(10); at >= 0; at = part.indexOf(10, from)) {
        held.add(Uint8List.sublistView(part, from, at));
        from = at + 1;
        if (found(held.takeBytes()) case final it?) return it;
      }
      held.add(Uint8List.sublistView(part, from));
    }
  } finally {
    file.closeSync();
  }
}

/// The size of [path] and when it changed; null without it.
///
/// Dart's own time has no nanoseconds, and the stores compare for equality.
FileMark? markOf(String path) {
  final out = Process.runSync('stat', ['-L', '-c', '%s %.9Y', path]);
  if (out.exitCode != 0) return null;
  final [size, time] = '${out.stdout}'.trim().split(' ');
  return (size: int.parse(size), nanos: _nanosOf(time));
}

/// When [path] changed, in seconds, as Python's `st_mtime`; null without it.
double? changedAt(String path) => switch (markOf(path)) {
  (size: _, :final nanos) => changedOf(nanos),
  null => null,
};

/// The transcripts under [root]: `PROJECT/SESSION.jsonl` and
/// `PROJECT/SESSION/subagents/agent-ID.jsonl`.
Future<Map<String, FileStamp>> findTranscripts(String root) async => {
  for (final MapEntry(key: path, value: mark) in (await findMarks(
    root,
  )).entries)
    path: (size: mark.size, changed: changedOf(mark.nanos)),
};

const int _mostFolders = 1000;

Future<List<String>> _find(String root, List<String> arguments) async {
  final found = await Process.run(
    'find',
    ['-L', ...arguments],
    workingDirectory: root,
    stdoutEncoding: const Utf8Codec(allowMalformed: true),
  );
  return '${found.stdout}'.split('\x00')..removeLast();
}

/// The same with the nanoseconds.
///
/// Level by level: the `find` of a session's shell waits for a place and reads
/// slowly when it goes through the whole folder, not when it looks at the top.
Future<Map<String, FileMark>> findMarks(String root) async {
  if (!Directory(root).existsSync()) return const {};
  const print = ['-printf', r'%s %T@ %p\0'];
  final top = await _find(root, [
    ...['.', '-mindepth', '2', '-maxdepth', '2'],
    ...['-type', 'f', '-name', '*.jsonl', ...print],
    ...['-o', '-type', 'd', '-printf', r'%p\0'],
  ]);
  bool isFolder(String line) => line.startsWith('./');
  final agents = [
    for (final folder in top.where(isFolder))
      if (Directory('$root/$folder/subagents').existsSync())
        '$folder/subagents',
  ];
  final files = top.where((line) => !isFolder(line)).toList();
  for (var at = 0; at < agents.length; at += _mostFolders) {
    files.addAll(
      await _find(root, [
        ...agents.skip(at).take(_mostFolders),
        ...['-mindepth', '1', '-maxdepth', '1', '-type', 'f'],
        ...['-name', 'agent-*.jsonl', ...print],
      ]),
    );
  }
  final out = <String, FileMark>{};
  for (final line in files) {
    final [size, changed, ...path] = line.split(' ');
    out['$root/${path.join(' ').substring(2)}'] = (
      size: int.parse(size),
      nanos: _nanosOf(changed),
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

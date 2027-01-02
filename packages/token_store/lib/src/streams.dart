/// The sessions that each run of the board started, from its streams.
/// Python: `tokens/items.py` and `tokens/stream_cache.py`.
library;

import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/files.dart';
import 'package:token_store/src/record.dart';

const String _suffix = '.stream.jsonl';

/// A line without it cannot be a result, so it is not parsed.
const String _mark = '"result"';

/// What a session of the board worked on.
typedef SessionItem = ({String item, String repo, String stage});

typedef _Stream = ({String path, int size, int changed});

/// What is known of one stream: its size, when it changed in nanoseconds, how
/// far it was read and its sessions.
typedef _Read = ({int size, int changed, int offset, List<String> sessions});

/// The sessions of the streams under one folder, kept in a file.
///
/// A stream only grows, so one that did not change is not opened again, and a
/// grown one is read from where the last whole line ended.
class StreamIndex {
  /// Loads what the last one saved; a broken file is an empty index.
  new(this.board) : _rows = _load('$board/kept/streams.json');

  /// The folder with one folder for each run.
  final String board;

  final Map<String, _Read> _rows;
  bool _isChanged = false;

  static Map<String, _Read> _load(String path) => {
    for (final MapEntry(:key, :value) in (readObject(path) ?? const {}).entries)
      if (value case [
        final int size,
        final int changed,
        final int offset,
        final List<Object?> sessions,
      ])
        key: (
          size: size,
          changed: changed,
          offset: offset,
          sessions: sessions.whereType<String>().toList(),
        ),
  };

  /// Session to what it worked on; the first stream that names it wins.
  Map<String, SessionItem> sessionItems() {
    final runs = <String, List<_Stream>>{};
    for (final stream in _streams()) {
      (runs[_folderOf(stream.path)] ??= []).add(stream);
    }
    final out = <String, SessionItem>{};
    for (final folder in runs.keys.toList()..sort(compareByCodePoint)) {
      final repo = readObject('$folder/state.json')?['repo'];
      final streams = runs[folder]!
        ..sort((a, b) => compareByCodePoint(a.path, b.path));
      for (final stream in streams) {
        final name = baseName(stream.path);
        final stem = name.substring(0, name.length - _suffix.length);
        final dash = stem.lastIndexOf('-');
        for (final id in _sessionsOf(stream)) {
          out[id] ??= (
            item: baseName(folder),
            repo: repo is String ? repo : '',
            stage: dash < 0 ? stem : stem.substring(0, dash),
          );
        }
      }
    }
    _save();
    return out;
  }

  static String _folderOf(String path) =>
      path.substring(0, path.lastIndexOf('/'));

  Iterable<_Stream> _streams() sync* {
    if (!Directory(board).existsSync()) return;
    final found = Process.runSync('find', [
      ...['-L', board, '-mindepth', '2', '-maxdepth', '2'],
      ...['-name', '*$_suffix', '-printf', r'%s %T@ %p\0'],
    ], stdoutEncoding: const Utf8Codec(allowMalformed: true));
    for (final line in '${found.stdout}'.split('\x00')) {
      final parts = line.split(' ');
      if (parts.length < 3) continue;
      // `find` writes more digits than a nanosecond has.
      final [whole, part] = '${parts[1]}.'.split('.').sublist(0, 2);
      yield (
        path: parts.sublist(2).join(' '),
        size: int.parse(parts[0]),
        changed: int.parse('$whole${part.padRight(9, '0').substring(0, 9)}'),
      );
    }
  }

  List<String> _sessionsOf(_Stream stream) {
    final old = _rows[stream.path];
    if (old != null &&
        old.size == stream.size &&
        old.changed == stream.changed) {
      return old.sessions;
    }
    final isGrown = old != null && stream.size > old.size;
    final start = isGrown ? old.offset : 0;
    final bytes = _bytesFrom(stream.path, start);
    final ids = {if (isGrown) ...old.sessions, ..._results(bytes)}.toList();
    _rows[stream.path] = (
      size: stream.size,
      changed: stream.changed,
      offset: start + bytes.lastIndexOf(0x0a) + 1,
      sessions: ids,
    );
    _isChanged = true;
    return ids;
  }

  static Uint8List _bytesFrom(String path, int start) {
    final file = File(path).openSync();
    try {
      file.setPositionSync(start);
      return file.readSync(file.lengthSync() - start);
    } finally {
      file.closeSync();
    }
  }

  static Iterable<String> _results(Uint8List bytes) sync* {
    for (final line in latin1.decode(bytes).split('\n')) {
      if (!line.contains(_mark)) continue;
      final text = utf8.decode(latin1.encode(line), allowMalformed: true);
      final event = loadLine(text);
      if (event == null || event['type'] != 'result') continue;
      final id = event['session_id'];
      if (id is String && id.isNotEmpty) yield id;
    }
  }

  void _save() {
    if (!_isChanged) return;
    _isChanged = false;
    final path = '$board/kept/streams.json';
    final draft = File('$path.$pid.part');
    try {
      draft
        ..parent.createSync(recursive: true)
        ..writeAsStringSync(
          jsonEncode({
            for (final MapEntry(:key, :value) in _rows.entries)
              key: [value.size, value.changed, value.offset, value.sessions],
          }),
        )
        ..renameSync(path);
    } on FileSystemException {
      // The next answer reads the streams again.
    }
  }
}

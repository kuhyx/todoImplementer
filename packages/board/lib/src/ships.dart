/// The ledger of finished parts: `ships.jsonl`, one line per part.
library;

import 'dart:convert';
import 'dart:io';

import 'package:board/src/files.dart';
import 'package:board/src/text.dart';
import 'package:python_compat/python_compat.dart';

const String _stream = '.stream.jsonl';

/// Adds a line for each of [parts] that [card] finished at [now].
void recordShips(
  String root,
  String card,
  Iterable<({String key, String title})> parts,
  double now,
) {
  final folder = '$root/$card';
  final read = readJson('$folder/state.json');
  final state = read is Map<String, Object?> ? read : const <String, Object?>{};
  final moment = DateTime.fromMicrosecondsSinceEpoch(
    (now * 1000000).round(),
    isUtc: true,
  );
  final base = {
    'card': card,
    'repo': switch (state['repo']) {
      final String repo => repo,
      _ => '',
    },
    'cycle': switch (state['cycle']) {
      final num cycle => cycle.toInt(),
      _ => 1,
    },
    'at': '${moment.toIso8601String().substring(0, 19)}+00:00',
    'kind': 'close',
    'sessions': _cycleSessions(folder, state),
  };
  for (final (:key, :title) in parts) {
    final line = {...base, 'part': key, 'title': title};
    appendLine('$root/ships.jsonl', pythonJsonEncode(line, sortKeys: true));
  }
}

/// The sessions since the last ship of this run, the oldest first.
List<String> _cycleSessions(String folder, Map<String, Object?> state) {
  final start = switch (state['cycle_at']) {
    final num at => at.toDouble(),
    _ => 0.0,
  };
  final streams = [
    for (final entry in Directory(folder).listSync())
      if (entry.path.endsWith(_stream))
        if (_epoch(entry.path) case final at when at >= start) (at, entry.path),
  ]..sort((a, b) => a.$1.compareTo(b.$1));
  final roles = state['sessions'];
  return {
    for (final (_, path) in streams) ..._sessionsIn(path),
    if (roles is Map<String, Object?>)
      for (final role in roles.values)
        if (role case {'session_id': final String id} when id.isNotEmpty) id,
  }.toList();
}

/// The time in `ROLE-TIME.stream.jsonl`; 0 when the name has none.
double _epoch(String path) {
  final name = withoutEnd(path.substring(path.lastIndexOf('/') + 1), _stream);
  final dash = name.lastIndexOf('-');
  return dash < 0 ? 0 : pythonFloatOf(name.substring(dash + 1)) ?? 0;
}

/// The id of each session that gave a result in this stream.
Iterable<String> _sessionsIn(String path) sync* {
  final text = utf8.decode(File(path).readAsBytesSync(), allowMalformed: true);
  for (final line in const LineSplitter().convert(text)) {
    if (!line.contains('result')) continue;
    try {
      if (pythonJsonDecode(line)
          case {'type': 'result', 'session_id': final String id}
          when id.isNotEmpty) {
        yield id;
      }
    } on FormatException {
      continue;
    }
  }
}

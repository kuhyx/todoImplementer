/// The todo notes, and when each was done: the time of its status in the first
/// backup that shows it. Python: `tokens/audit/notes_backlog.py`.
///
/// The app keeps no such time itself.
library;

import 'dart:convert';
import 'dart:io';

import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/audit/cache.dart';
import 'package:token_store/src/files.dart';
import 'package:token_store/src/places.dart';
import 'package:token_store/src/record.dart';

const List<String> _statuses = ['todo', 'inProgress', 'done', 'abandoned'];

/// The statuses that end a note.
const Set<String> kClosed = {'done', 'abandoned'};

final RegExp _marker = pythonRegExp(
  r'^<!--\s*@note\s+(.*?)\s*-->[ \t]*$',
  multiLine: true,
);
final RegExp _attribute = pythonRegExp(r'(\w+)="([^"]*)"');
final RegExp _clock = pythonRegExp(
  r'(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?)Z',
);

/// One note; [doneAt] only when it is done or abandoned.
typedef Note = ({
  String id,
  String title,
  String body,
  String priority,
  String status,
  double? updated,
  double? doneAt,
});

/// A status, and the clock of the device that set it.
typedef NoteStatus = (int value, String clock);

/// The status and the time at which a note first had it.
typedef _Seen = Map<String, Map<String, double>>;

double? _localTime(String? text) {
  final moment = text == null ? null : pythonInstantOf(text);
  if (moment == null) return null;
  if (moment.isUtc) return secondsOf(moment);
  // Python adds the fraction to the whole seconds of a local time.
  final micros = moment.millisecond * 1000 + moment.microsecond;
  return (moment.microsecondsSinceEpoch - micros) ~/ 1000000 + micros / 1e6;
}

/// The notes in the [text] of a `BACKLOG.md`, without the time of the end.
List<Note> notesIn(String text) {
  final markers = _marker.allMatches(text).toList();
  return [
    for (final (at, marker) in markers.indexed)
      _noteOf(
        {
          for (final match in _attribute.allMatches(marker[1]!))
            match[1]!: match[2]!,
        },
        pythonStrip(
          text.substring(
            marker.end,
            at + 1 < markers.length ? markers[at + 1].start : null,
          ),
        ),
      ),
  ];
}

Note _noteOf(Map<String, String> named, String body) {
  final status = named['status'];
  final first = body.isEmpty ? '' : pythonSplitLines(body).first;
  return (
    id: named['id'] ?? '',
    title: pythonStrip(first.replaceFirst(RegExp('^#+'), '')),
    body: body,
    priority: named['priority'] ?? 'medium',
    status: _statuses.contains(status) ? status! : 'todo',
    updated: _localTime(named['updated']),
    doneAt: null,
  );
}

NoteStatus? _statusOf(Object? note) {
  final data = objectOf(note);
  if (data == null || pythonTruthOf(data['deleted'])) return null;
  return switch (objectOf(data['fields'])?['status']) {
    [final int value, final String clock] => (value, clock),
    _ => null,
  };
}

/// The last status of each note in the [devices] of a backup.
Map<String, NoteStatus> statusesIn(Json devices) {
  final merged = <String, NoteStatus>{};
  for (final raw in devices.values) {
    final document = raw is String ? loadLine(raw) : objectOf(raw);
    for (final MapEntry(:key, :value) in (document ?? const {}).entries) {
      final found = _statusOf(value);
      if (found == null) continue;
      final held = merged[key];
      if (held == null || compareByCodePoint(found.$2, held.$2) > 0) {
        merged[key] = found;
      }
    }
  }
  return merged;
}

Map<String, NoteStatus> _readBackup(String path) {
  try {
    final bytes = gzip.decode(File(path).readAsBytesSync());
    final data = loadLine(utf8.decode(bytes));
    final notes = objectOf(objectOf(data?['todo-sync'])?['notes']);
    return statusesIn(notes ?? const {});
  } on FileSystemException {
    return const {};
  } on FormatException {
    return const {};
  }
}

Map<String, NoteStatus> _backup(MarkedFile file, AuditCache cache) {
  if (cache.load('dump', file) case final Json held) {
    return {
      for (final MapEntry(:key, :value) in held.entries)
        if (value case [final int status, final String clock])
          key: (status, clock),
    };
  }
  final found = _readBackup(file.path);
  cache.store('dump', file, {
    for (final MapEntry(:key, value: (status, clock)) in found.entries)
      key: [status, clock],
  });
  return found;
}

_Seen _firstSeen(String folder, AuditCache cache) {
  final seen = <String, Map<String, double>>{};
  for (final name in namesIn(folder)) {
    if (!name.startsWith('kuhy-syncs-') || !name.endsWith('.json.gz')) continue;
    final mark = markOf('$folder/$name');
    if (mark == null) continue;
    final backup = _backup((path: '$folder/$name', mark: mark), cache);
    for (final MapEntry(key: id, value: (value, clock)) in backup.entries) {
      final status = _statuses.elementAtOrNull(value < 0 ? 0 : value) ?? 'todo';
      final time = _clock.matchAsPrefix(clock)?[1];
      if (!kClosed.contains(status) || time == null) continue;
      final moment = pythonInstantOf('${time}Z');
      if (moment == null) continue;
      (seen[id] ??= {})[status] ??= secondsOf(moment);
    }
  }
  return seen;
}

/// The file that the app exports its notes to.
String backlogOf(Places places) => '${places.sources}/todo/BACKLOG.md';

/// All notes; null without a `BACKLOG.md`.
List<Note>? notesOf(Places places, AuditCache cache) {
  final text = pythonReadText(backlogOf(places));
  if (text == null) return null;
  final seen = _firstSeen('${places.home}/data/cloud/firebase_backups', cache);
  return [
    for (final note in notesIn(text))
      if (!kClosed.contains(note.status))
        note
      else
        (
          id: note.id,
          title: note.title,
          body: note.body,
          priority: note.priority,
          status: note.status,
          updated: note.updated,
          doneAt: seen[note.id]?[note.status] ?? note.updated,
        ),
  ];
}

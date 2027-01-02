/// Reads the answers of the todo app.
library;

import 'package:board/src/notes/task.dart';
import 'package:board/src/text.dart';
import 'package:python_compat/python_compat.dart';

const Map<String, String> _statuses = {
  'todo': 'todo',
  'in_progress': 'in progress',
  'done': 'done',
  'abandoned': 'abandoned',
};
final RegExp _added = pythonRegExp(r'^(?:added|appended to) (\S+)');

/// A status as the todo app writes it.
String toWire(String status) => status.replaceAll(' ', '_');

String _status(String wire) =>
    _statuses[wire] ??
    (throw TodoError(
      'unknown task status ${pythonReprOf(wire)} in server reply',
    ));

/// `claude` for a note that Claude made, else `kuhy`.
String creator(String? value) =>
    value != null && pythonStrip(value).toLowerCase() == 'claude'
    ? 'claude'
    : 'kuhy';

Never _malformed(String what, String text) =>
    throw TodoError('malformed $what: ${pythonReprOf(cut(text, 80))}');

/// The notes of a `list_tasks` answer.
List<Task> parseList(String text) {
  if (pythonStrip(text) == 'no tasks match') return const [];
  return [
    for (final line in text.split('\n'))
      switch (line.split('\t')) {
        [
          final id,
          final status,
          final priority,
          final repo,
          final title,
          ...final more,
        ] =>
          Task(
            id: cut(id, 8),
            title: title,
            repo: repo == '-' ? null : repo,
            status: _status(status),
            priority: priority,
            createdBy: creator(more.firstOrNull),
          ),
        _ => _malformed('list line', line),
      },
  ];
}

/// The note of a `get_task` answer.
Task parseDetail(String text) {
  final at = text.indexOf('\n---\n');
  final head = at < 0 ? text : text.substring(0, at);
  final meta = {
    for (final line in head.split('\n'))
      if (line.indexOf(': ') case final colon when colon >= 0)
        line.substring(0, colon): line.substring(colon + 2),
  };
  final (id, status, priority) = (meta['id'], meta['status'], meta['priority']);
  if (at < 0 || id == null || status == null || priority == null) {
    _malformed('task detail', text);
  }
  final note = pythonStrip(text.substring(at + 5));
  final end = note.contains('\n') ? note.indexOf('\n') : note.length;
  final title = note.substring(0, end).replaceFirst(RegExp('^#+'), '');
  return Task(
    id: cut(id, 8),
    title: pythonStrip(title),
    body: pythonStrip(note.substring(end)),
    repo: meta['repo'],
    status: _status(status),
    priority: priority,
    doneCheck: meta['done_check'],
    createdBy: creator(meta['created_by'] ?? meta['by']),
    evidence: meta['evidence'],
  );
}

/// The id in an `add_task` answer.
String addedId(String text) {
  final found = _added.matchAsPrefix(text);
  if (found == null) _malformed('add_task reply', text);
  return cut(found.group(1)!, 8);
}

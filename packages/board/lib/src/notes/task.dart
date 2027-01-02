/// A note of the todo app, and why a call to that app failed.
library;

/// The todo app refused a call or gave no answer. It never means "no notes".
class TodoError implements Exception {
  /// With the words to show.
  const new(this.message);

  /// What went wrong.
  final String message;

  @override
  String toString() => message;
}

/// The todo app gave no answer: ask again later.
class UnreachableError extends TodoError {
  /// With the words to show.
  const new(super.message);
}

/// Whether the todo app said that it has no such note.
bool isAbsent(Object error) =>
    error is TodoError && error.message.contains('no live note with id');

/// The words of a failure with the name of the todo app in front.
String upstreamText(String text) =>
    text.startsWith('todo MCP') ? text : 'todo MCP: $text';

/// One note.
class Task {
  /// As the todo app sent it.
  const new({
    required this.id,
    required this.title,
    required this.status,
    required this.priority,
    this.body = '',
    this.repo,
    this.doneCheck,
    this.createdBy = 'kuhy',
    this.evidence,
  });

  /// The first 8 letters of its id.
  final String id;

  /// Its first line.
  final String title;

  /// The rest of its text; empty in a list.
  final String body;

  /// `owner/name`.
  final String? repo;

  /// `todo`, `in progress`, `done` or `abandoned`.
  final String status;

  /// Its priority.
  final String priority;

  /// Its `done_check`; null in a list.
  final String? doneCheck;

  /// `kuhy` or `claude`.
  final String createdBy;

  /// What its close said.
  final String? evidence;
}

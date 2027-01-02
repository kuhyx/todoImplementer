/// The `## ` sections of a note, each of them one piece of work.
library;

import 'package:board/src/notes/task.dart';
import 'package:board/src/notes/umbrella.dart';
import 'package:board/src/text.dart';
import 'package:python_compat/python_compat.dart';

final RegExp _heading = pythonRegExp(r'^## (?!#)(\[x\] )?(.*)$');
final RegExp _check = pythonRegExp(
  r'^done_check:\s*`?(.*?)`?\s*$',
  ignoreCase: true,
);

/// The labels of one prompt: a note with only these headings is one task.
const Set<String> promptLabels = {
  'what',
  'where',
  'why',
  'how',
  'must',
  'must not',
  'done',
  'verify',
  'known',
  'context',
  'constraints',
  'scope',
  'goal',
  'read first',
};

/// One section of a note as a piece of work.
class Item {
  /// From the note [noteId].
  const new({
    required this.noteId,
    required this.index,
    required this.title,
    required this.body,
    required this.repo,
    required this.status,
    required this.doneCheck,
    this.createdBy = 'kuhy',
    this.noteCheck,
  });

  /// The id of the note.
  final String noteId;

  /// The place of the section in the note.
  final int index;

  /// Its heading.
  final String title;

  /// Its text.
  final String body;

  /// `owner/name` of the note.
  final String? repo;

  /// The status of the note, or `done` for a closed section.
  final String status;

  /// Its own `done_check`.
  final String? doneCheck;

  /// Who made the note.
  final String createdBy;

  /// The `done_check` of the note, which this piece does not use.
  final String? noteCheck;
}

/// A `## ` heading and the lines below it.
class Section {
  /// At line [heading].
  new(this.heading, this.title, {required this.done});

  /// The number of its line.
  final int heading;

  /// Without `## ` and `[x] `.
  final String title;

  /// Its heading has `[x]`.
  final bool done;

  /// The lines up to the next heading.
  final List<String> lines = [];
}

String _labelOf(Section part) =>
    pythonStrip(part.title.toLowerCase().replaceFirst(RegExp(r':+$'), ''));

/// Whether the sections are only the labels of one prompt.
bool isPrompt(List<Section> found) =>
    found.length >= 2 &&
    found.every((part) => promptLabels.contains(_labelOf(part)));

/// The sections of a note; the labels of a prompt are none.
List<Section> sections(String body) {
  final found = headed(body);
  return isPrompt(found) ? const [] : found;
}

/// Every `## ` heading outside a code fence.
List<Section> headed(String body) {
  final found = <Section>[];
  var fenced = false;
  for (final (number, line) in body.split('\n').indexed) {
    if (stripLeft(line).startsWith('```')) fenced = !fenced;
    final match = fenced ? null : _heading.matchAsPrefix(line);
    if (match != null) {
      final done = match.group(1) != null;
      found.add(Section(number, pythonStrip(match.group(2)!), done: done));
    } else if (found.isNotEmpty) {
      found.last.lines.add(line);
    }
  }
  return found;
}

/// One piece per section; a note without sections is one piece.
List<Item> splitItems(Task task) {
  final parts = sections(task.body);
  Item whole(Section? part, int index) {
    if (part == null) {
      return Item(
        noteId: task.id,
        index: 0,
        title: task.title,
        body: task.body,
        repo: task.repo,
        status: task.status,
        doneCheck: task.doneCheck,
        createdBy: task.createdBy,
      );
    }
    final lines = [
      for (final line in part.lines)
        if (!(part.done && line.startsWith('closed:'))) line,
    ];
    final own = lines
        .map((line) => _check.matchAsPrefix(pythonStrip(line))?.group(1))
        .nonNulls
        .firstOrNull;
    final check = own != null && own.isNotEmpty
        ? own
        : (parts.length == 1 ? task.doneCheck : null);
    return Item(
      noteId: task.id,
      index: index,
      title: part.title,
      body: pythonStrip(lines.join('\n')),
      repo: task.repo,
      status: part.done ? 'done' : task.status,
      doneCheck: check,
      createdBy: task.createdBy,
      noteCheck: check == null ? task.doneCheck : null,
    );
  }

  if (parts.isEmpty || isUmbrella(task.body)) return [whole(null, 0)];
  return [for (final (index, part) in parts.indexed) whole(part, index)];
}

/// The note with section [index] closed and a `closed:` line below it.
String markDone(String body, int index, String evidence) {
  final part = sections(body)[index];
  final words = evidence
      .split(pythonRegExp(r'\s+'))
      .where((word) => word.isNotEmpty);
  final lines = body.split('\n')
    ..replaceRange(part.heading, part.heading + 1, [
      '## [x] ${part.title}',
      'closed: ${words.join(' ')}',
    ]);
  return lines.join('\n');
}

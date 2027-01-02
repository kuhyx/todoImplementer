/// The one note that holds every ticket the board makes by itself.
///
/// The note has the title and the signature of each ticket. The whole text is
/// in `auto-tickets/LABEL.md`, where the session reads it.
library;

import 'dart:convert';
import 'dart:io';

import 'package:board/src/errors/marks.dart';
import 'package:board/src/files.dart';
import 'package:board/src/notes/client.dart';
import 'package:board/src/notes/compact.dart';
import 'package:board/src/notes/task.dart';
import 'package:board/src/notes/umbrella.dart';
import 'package:board/src/process.dart';
import 'package:board/src/text.dart';
import 'package:crypto/crypto.dart';
import 'package:python_compat/python_compat.dart';

const String _title =
    'Automatic tasks: every ticket the board files itself '
    '(Sonnet, lowest priority)';
const String _marker = 'Automatic: all';
const String _top = '# $_title\nUmbrella: per-repo\nTier: sonnet\n$_marker';

/// The most bytes that the todo app takes for one note.
const int _most = 15 * 1024;

/// The app counts `# TITLE`, an empty line and the body.
bool _fits(Task? note, String body) =>
    utf8.encode('# ${note?.title ?? _title}\n\n$body').length <= _most;

/// Makes a note from a text and gives its id.
typedef AddNote = Future<String> Function(String text);

/// One ticket: its repo, its errors and its text.
typedef Ticket = ({String repo, List<String> keys, String text});

/// The name of a ticket: the same for the same first error.
String labelOf(List<String> keys) =>
    '${sha1.convert(utf8.encode(keys.first))}'.substring(0, 8);

/// The note as it is now.
class AutoNote {
  /// Its id is kept in [root]; [add] makes a new note.
  new(this.root, this._app, {required this._add});

  /// The folder of the board.
  final String root;
  final TodoClient _app;
  final AddNote _add;
  Task? _note;

  String get _file => '$root/auto-note.json';

  String _pathOf(String label) => '$root/auto-tickets/$label.md';

  /// Reads the note; there is none when every ticket is done.
  ///
  /// Throws a [TodoError] when the todo app does not answer.
  Future<void> read() async => _note = await _find();

  Future<Task?> _find() async {
    if (readJson(_file) case {'id': final String id}) {
      try {
        final kept = await _app.getTask(id);
        if (_isOpen(kept)) return kept;
      } on TodoError catch (error) {
        if (!isAbsent(error)) rethrow;
      }
    }
    for (final idea in await _app.listIdeas()) {
      if (!idea.title.endsWith(_title)) continue;
      final found = await _app.getTask(idea.id);
      if (!_isOpen(found)) continue;
      writeJson(_file, {'id': found.id});
      return found;
    }
    return null;
  }

  bool _isOpen(Task note) {
    final top = note.body.split('\n## ').first.split('\n').map(pythonStrip);
    return note.status != 'done' &&
        note.status != 'abandoned' &&
        isUmbrella(note.body) &&
        top.contains(_marker);
  }

  List<Child> get _tickets => children(_note?.body ?? '');

  /// The ticket of the error [key]. A done one counts until the note closes;
  /// a dropped one does not.
  Child? holding(String key) => _tickets
      .where((one) => !one.dropped && signatures(one.text).contains(key))
      .firstOrNull;

  /// The open tickets.
  Iterable<Child> get open => _tickets.where((one) => !one.done);

  /// The whole text of [ticket].
  String textOf(Child ticket) {
    final keys = signatures(ticket.text);
    if (keys.isEmpty) return ticket.text;
    try {
      return File(_pathOf(labelOf(keys))).readAsStringSync();
    } on FileSystemException {
      return ticket.text;
    }
  }

  /// Keeps [text] as the whole text of the ticket of [keys].
  void write(List<String> keys, String text) =>
      writeText(_pathOf(labelOf(keys)), text);

  Future<void> _change(String Function(String body) change) async {
    await _app.editBody(_note!.id, change);
    await read();
  }

  /// Adds the error [key] to [ticket], and [block] to its whole text.
  Future<void> join(Child ticket, String key, List<String> block) async {
    final whole = textOf(ticket);
    await _change(
      (body) => appendToChild(body, ticket.index, ['Error-Signature: $key']),
    );
    write(signatures(ticket.text), [stripRight(whole), ...block].join('\n'));
  }

  /// Takes [tickets] off the note: nobody works on them.
  Future<void> drop(List<Child> tickets) => _change(
    (body) => tickets.fold(body, (text, one) => tick(text, one.label, '-')),
  );

  /// Puts as many of [tickets] on the note as it has room for. Without an
  /// open note it makes one.
  Future<void> file(List<Ticket> tickets) async {
    for (final one in tickets) {
      final kept = File(_pathOf(labelOf(one.keys)));
      // A longer text has more detail, such as the twins that joined it.
      if (!kept.existsSync() || kept.lengthSync() < one.text.length) {
        write(one.keys, one.text);
      }
    }
    final more = [
      for (final one in tickets)
        (repo: one.repo, label: labelOf(one.keys), text: _shortOf(one.text)),
    ];
    final note = _note;
    final body = note?.body ?? _top;
    var room = 0;
    while (room < more.length &&
        _fits(note, addChildren(body, more.sublist(0, room + 1)))) {
      room += 1;
    }
    if (room == 0) return;
    final taken = more.sublist(0, room);
    if (note != null) {
      return await _change((body) => addChildren(body, taken));
    }
    final id = cut(await _add(addChildren(_top, taken)), 8);
    // First of all: a later run must find it, and not make a second one.
    writeJson(_file, {'id': id});
    for (final wait in [1, 2, 4]) {
      // The app may serve a new note a moment later.
      try {
        await read();
      } on TodoError {
        _note = null;
      }
      if (_note != null) return;
      await Future<void>.delayed(Duration(seconds: wait));
    }
    await read();
    if (_note == null) throw TodoError('the new note $id does not read back');
  }

  /// The title and the lines that say which ticket it is.
  static String _shortOf(String text) {
    final lines = text.split('\n').where((l) => pythonStrip(l).isNotEmpty);
    return [
      cut(lines.first, 160),
      ...lines.skip(1).where(keepLine).map(pythonStrip),
    ].join('\n');
  }
}

/// Adds a note with the command of the todo app. Its tools need a repo, and
/// this note has none.
AddNote noteAdder(Map<String, String> env) => (text) async {
  final own = env['TODOIMPL_TODO_NOTE'] ?? '';
  final url = env['TODOIMPL_MCP_URL'] ?? '';
  if (own.isEmpty && url.isNotEmpty && url != todoUrl) {
    throw const TodoError(
      'TODOIMPL_TODO_NOTE must name the command of the todo app at '
      'TODOIMPL_MCP_URL: the usual one writes the notes of kuhy',
    );
  }
  final home = switch (env['TODOIMPL_TODO_APP']) {
    null || '' => '${env['HOME']}/src/todo',
    final given => given,
  };
  final Done? done;
  try {
    done = await capture(
      [
        ...own.isEmpty ? ['dart', 'run', 'bin/todo_note.dart'] : own.split(' '),
        ...['--text', text, '--by', 'claude'],
      ],
      env: env,
      folder: own.isEmpty ? home : null,
      limit: const Duration(seconds: 55),
    );
  } on ProcessException catch (error) {
    throw TodoError('cannot run the command of the todo app: $error');
  }
  final id = pythonStrip(done?.out ?? '').split(RegExp(r'\s+')).last;
  if (done?.code != 0 || !RegExp(r'^[0-9a-f-]{8,36}$').hasMatch(id)) {
    throw TodoError('the todo app added no note: ${done?.err ?? 'too slow'}');
  }
  return id;
};

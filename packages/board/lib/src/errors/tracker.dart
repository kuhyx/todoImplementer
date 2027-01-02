/// One ticket for each open error (DOCS-errors.md).
library;

import 'dart:io';

import 'package:board/src/errors/archived.dart';
import 'package:board/src/errors/auto_note.dart';
import 'package:board/src/errors/ledger.dart';
import 'package:board/src/errors/marks.dart';
import 'package:board/src/errors/record.dart';
import 'package:board/src/errors/sources.dart';
import 'package:board/src/errors/ticket_text.dart';
import 'package:board/src/notes/compact.dart';
import 'package:board/src/notes/task.dart';
import 'package:python_compat/python_compat.dart';

typedef _New = ({AppError error, String title, String text});

/// How often in a row a ticket may be away before somebody closed it by hand:
/// a ship may be closing it now.
const int _away = 2;

/// One look at every error.
class Tracker {
  /// At the time [now], in seconds.
  new(
    this.root, {
    required this.sources,
    required this.note,
    required this.archived,
    required this.now,
    required this.warn,
  });

  /// The folder of the board.
  final String root;

  /// Where the errors come from.
  final Sources sources;

  /// Where the tickets are.
  final AutoNote note;

  /// The repos without tickets.
  final ArchivedRepos archived;

  /// The time, in seconds.
  final double now;

  /// Gets one line for each problem.
  final void Function(String line) warn;

  final List<_New> _new = [];
  final Map<String, int> _done = {};

  void _count(String what) => _done[what] = (_done[what] ?? 0) + 1;

  /// Tells the sources what is fixed, then keeps the tickets up to date.
  /// Gives how much of each it did.
  Future<Map<String, int>> run() async {
    final found = sources.read();
    await _settle();
    try {
      await note.read();
    } on TodoError catch (error) {
      // A ticket that nobody can see is not away.
      warn('no ticket looked at: $error');
      return _done;
    }
    final known = loadErrors(root);
    for (final error in found.where((one) => one.isOpen)) {
      try {
        await _track(error, known[error.key]);
      } on TodoError catch (problem) {
        warn('${error.key}: no ticket made: $problem');
      }
    }
    try {
      await _file();
      await _dropArchived();
    } on TodoError catch (error) {
      warn('${_new.length} tickets wait: $error');
    }
    return _done;
  }

  Future<void> _settle() async {
    for (final MapEntry(:key, value: entry) in loadErrors(root).entries) {
      if (entry['state'] != 'shipped') continue;
      final colon = key.indexOf(':');
      if (colon < 0) continue;
      final app = key.substring(0, colon);
      if (!await sources.resolve(app, key.substring(colon + 1))) {
        warn('$key: its source does not take the fix, trying again');
        continue;
      }
      final (repo, commit) = (entry['repo'], entry['commit']);
      putError(root, key, {
        'state': 'fixed',
        'fixed_build': repo is String && commit is String
            ? await sources.buildOf(app, repo, commit)
            : 0,
        'installed_at': entry['shipped_at'] ?? 0,
      });
      _count('settled');
    }
  }

  Future<void> _track(AppError error, Entry? entry) async {
    final key = error.key;
    if (await archived.has(error.repo)) {
      if (entry != null) dropError(root, key);
      return;
    }
    if (entry?['state'] == 'shipped') return;
    if (entry != null && entry['state'] == 'fixed') {
      final build = _reopens(entry, error);
      if (build == null) return;
      dropError(root, key);
      _count('reopened');
      return await _create(error, fixedIn: build);
    }
    final ticket = note.holding(key);
    if (ticket == null) {
      return entry == null
          ? await _create(error)
          : await _missing(error, entry);
    }
    if (entry == null) {
      _put(error, ticket.title);
    } else if (pythonTruthOf(entry['missing'])) {
      putError(root, key, {'missing': 0});
    }
    if (entry?['count'] == error.count) return;
    _see(error, signatures(ticket.text));
    putError(root, key, {'count': error.count});
  }

  /// The build of the fix when this error came after it, else null.
  ///
  /// Without a build on both sides the time decides: a phone may still send
  /// what it had before.
  int? _reopens(Entry entry, AppError error) {
    final fixed = switch (entry['fixed_build']) {
      final int build => build,
      _ => 0,
    };
    if (error.build > 0 && fixed > 0) {
      return error.build >= fixed ? fixed : null;
    }
    final seen = pythonInstantOf(error.lastSeen);
    final since = entry['installed_at'];
    if (seen == null || since is! num) return null;
    return secondsOf(seen) > since ? fixed : null;
  }

  Future<void> _missing(AppError error, Entry entry) async {
    final times = switch (entry['missing']) {
      final int times => times + 1,
      _ => 1,
    };
    if (times < _away) {
      return putError(root, error.key, {'missing': times});
    }
    // A ship may have written the file since this run read it.
    if (loadErrors(root)[error.key]?['state'] != 'ticket') return;
    dropError(root, error.key);
    await _create(error);
  }

  void _put(AppError error, String title, {int count = 0}) =>
      putError(root, error.key, {
        'state': 'ticket',
        'repo': error.repo,
        'title': title,
        'count': count,
        'starts': 0,
        'missing': 0,
      });

  /// Writes the new count in the text that the session reads. The note has no
  /// count: it would change each minute, and it has a size limit.
  void _see(AppError error, List<String> keys) {
    final file = File('$root/auto-tickets/${labelOf(keys)}.md');
    if (!file.existsSync()) return;
    final lines = file.readAsStringSync().split('\n');
    var first = 0;
    for (final (at, line) in lines.indexed) {
      final key = signatures(line).firstOrNull;
      if (key == null) continue;
      if (key == error.key) {
        final seen = lines
            .sublist(first, at)
            .indexWhere((l) => l.trimLeft().startsWith('Seen:'));
        seen < 0
            ? lines.insert(at, seenOf(error))
            : lines[first + seen] = seenOf(error);
        return note.write(keys, lines.join('\n'));
      }
      first = at + 1;
    }
  }

  Future<void> _create(AppError error, {int? fixedIn}) async {
    final title = titleOf(error);
    final body = bodyOf(error, fixedIn: fixedIn);
    final text = trimTicket('$title\n\n${pythonStrip(body)}');
    final issue = issueOf(error.app, text);
    for (final ticket in note.open) {
      if (ticket.repo != error.repo) continue;
      final keys = signatures(ticket.text);
      if (!keys.contains(error.key)) {
        if (!issuesOf(keys, note.textOf(ticket)).contains(issue)) continue;
        await note.join(ticket, error.key, blockOf(text));
        _count('joined');
      }
      return _put(error, ticket.title);
    }
    _new.add((error: error, title: title, text: text));
  }

  Future<void> _file() async {
    final groups = <String, List<_New>>{};
    for (final one in _new) {
      final issue = issueOf(one.error.app, one.text);
      groups.putIfAbsent('${one.error.repo}|$issue', () => []).add(one);
    }
    if (groups.isEmpty) return;
    await note.file([
      for (final [first, ...twins] in groups.values)
        (
          repo: first.error.repo,
          keys: [
            for (final one in [first, ...twins]) one.error.key,
          ],
          text: [
            first.text,
            for (final twin in twins) ...blockOf(twin.text),
          ].join('\n'),
        ),
    ]);
    // What the note had no room for waits for a later run.
    for (final one in _new) {
      if (note.holding(one.error.key) == null) continue;
      _put(one.error, one.title, count: one.error.count);
      _count('filed');
    }
  }

  Future<void> _dropArchived() async {
    final gone = [
      for (final ticket in note.open)
        if (signatures(ticket.text).isNotEmpty &&
            await archived.has(ticket.repo))
          ticket,
    ];
    if (gone.isEmpty) return;
    await note.drop(gone);
    _done['dropped'] = gone.length;
  }
}

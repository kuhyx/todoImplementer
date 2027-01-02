/// Closes the finished tickets of a card.
library;

import 'dart:convert';
import 'dart:io';

import 'package:board/src/errors/marks.dart';
import 'package:board/src/errors/shipmark.dart';
import 'package:board/src/files.dart';
import 'package:board/src/notes/client.dart';
import 'package:board/src/notes/items.dart';
import 'package:board/src/notes/task.dart';
import 'package:board/src/notes/umbrella.dart';
import 'package:board/src/ships.dart';
import 'package:crypto/crypto.dart';
import 'package:python_compat/python_compat.dart';

/// What a closed section says when the session gives no other reason.
const String closeEvidence =
    'closed by its session: fixed, pushed and deployed';

/// A name that cannot be closed. Nothing was written.
class CloseError implements Exception {
  /// With the words to show.
  const new(this.message);

  /// What is wrong with the name.
  final String message;

  @override
  String toString() => message;
}

/// One thing to close: the box [label] of an umbrella, or the section [item].
typedef _Target = ({
  String name,
  String note,
  String title,
  String text,
  bool done,
  String? label,
  Item? item,
});

/// The card of a repo: 8 letters of the hash of its name, then `-0`.
String repoCardId(String repo) {
  final name = utf8.encode(pythonStrip(repo).toLowerCase());
  return '${'${sha1.convert(name)}'.substring(0, 8)}-0';
}

/// Closes tickets of one card.
class Closing {
  /// For [card], whose run is in the folder [root].
  new(this._client, this.root, this.card, this._head);

  final TodoClient _client;
  final HeadOf _head;

  /// The folder of the board.
  final String root;

  /// The id of the card.
  final String card;

  final Map<String, Task?> _seen = {};

  /// Closes what [names] mean and says what it did, a line for each thing.
  ///
  /// It checks every name before it writes. The note of an umbrella stays
  /// open: to close it is to end the session that runs this.
  Future<List<String>> close(
    List<String> names, {
    required double now,
    String evidence = closeEvidence,
  }) async {
    final targets = await _resolve(names);
    final open = targets.where((target) => !target.done).toList();
    final lines = [
      for (final target in targets)
        if (target.done) 'already closed: ${target.name}',
    ];
    final boxes = <String, List<String>>{};
    for (final (:note, :label, name: _, title: _, text: _, done: _, item: _)
        in open) {
      if (label != null) boxes.putIfAbsent(note, () => []).add(label);
    }
    for (final MapEntry(key: note, value: labels) in boxes.entries) {
      await _client.editBody(note, (body) => labels.fold(body, tick));
      lines.addAll(labels.map((label) => 'ticked: $label'));
    }
    for (final target in open) {
      final item = target.item;
      if (item == null) continue;
      await _client.closeItem(item, evidence);
      lines.add('closed: ${target.name}');
    }
    if (open.isNotEmpty && Directory('$root/$card').existsSync()) {
      recordShips(root, card, [
        for (final target in open) (key: target.name, title: target.title),
      ], now);
    }
    final texts = targets.map((target) => target.text);
    final marked = await markTexts(root, texts, now, _head);
    return [
      ...lines,
      for (final MapEntry(:key, :value) in marked.entries) '$key: $value',
    ];
  }

  Future<List<_Target>> _resolve(List<String> names) async {
    final moved = _moved();
    final found = <_Target>[];
    for (final name in {...names}) {
      final target = await _child(name) ?? await _part(moved[name] ?? name);
      if (!isOwn(target.text)) {
        throw CloseError(
          "$name: kuhy's own work (no Error-Signature or Reset-Key line); "
          'his Done click closes it',
        );
      }
      found.add(target);
    }
    return found;
  }

  /// The new name of each part whose note went into another note.
  Map<String, String> _moved() => switch (readJson('$root/$card/state.json')) {
    {'moved_parts': final Map<String, Object?> moved} => {
      for (final MapEntry(:key, :value) in moved.entries)
        if (value is String) key: value,
    },
    _ => const {},
  };

  /// The note [id]; null when the app has no such note.
  Future<Task?> _note(String id) async {
    if (_seen.containsKey(id)) return _seen[id];
    try {
      return _seen[id] = await _client.getTask(id);
    } on TodoError catch (error) {
      // No answer or a bad token says nothing about the note.
      if (!isAbsent(error)) rethrow;
      return _seen[id] = null;
    }
  }

  Future<_Target?> _child(String name) async {
    final note = card.split('-').first;
    final task = await _note(note);
    if (task == null || !isUmbrella(task.body)) return null;
    final kids = children(task.body, note);
    final kid =
        kids.where((k) => k.label == name || k.cid == name).firstOrNull ??
        kids
            .where((k) => !name.contains('-') && k.key == name && k.occ == 0)
            .firstOrNull;
    if (kid == null) return null;
    if (kid.dropped) {
      throw CloseError(
        '$name: dropped from the umbrella ([-]), not closed here',
      );
    }
    return (
      name: name,
      note: note,
      title: kid.title,
      text: kid.text,
      done: kid.done,
      label: kid.label,
      item: null,
    );
  }

  Future<_Target> _part(String name) async {
    final found = RegExp(r'^(.{8})-([0-9]{1,9})$').firstMatch(name);
    final note = found?.group(1) ?? '';
    final task = found == null ? null : await _note(note);
    if (found == null || task == null) {
      throw CloseError(
        '$name: no umbrella child or part of $card has this name',
      );
    }
    if (isUmbrella(task.body)) {
      throw CloseError(
        '$name: note $note is an umbrella; name one of its children '
        '(its box label)',
      );
    }
    final index = found.group(2)!;
    final item = splitItems(task).elementAtOrNull(int.parse(index));
    if (item == null) {
      throw CloseError('$name: note $note has no section $index');
    }
    final repo = item.repo ?? '';
    final isHere = card.split('-').first == note;
    if (!isHere && (repo.isEmpty || repoCardId(repo) != card)) {
      throw CloseError('$name: not a part of card $card');
    }
    return (
      name: name,
      note: note,
      title: item.title,
      text: item.body,
      done: item.status == 'done',
      label: null,
      item: item,
    );
  }
}

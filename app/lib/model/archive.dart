/// The Notes page's notes: every note of the todo store, the closed ones too
/// (`contracts/notes.schema.json`), and which of them a search keeps.
library;

import 'dart:math' show min;

import 'package:flutter/foundation.dart';
import 'package:fuzzy_search/fuzzy_search.dart';
import 'package:todo_implementer/model/board.dart' show NoteImage;
import 'package:todo_implementer/model/json.dart';

/// The statuses of a note, as `note_set` takes them.
const kNoteStatuses = ['todo', 'in progress', 'done', 'abandoned'];

/// The priorities of a note, the most urgent first.
const kNotePriorities = ['high', 'medium', 'low'];

final _image = RegExp(
  r'/todo-images/([A-Za-z0-9_-]+)/([A-Za-z0-9_-]+\.(?:png|jpe?g|webp|gif))\b',
);
final _marks = RegExp(r'^[#>*\-\s]+');
final _merged = RegExp('merged into ([0-9a-f]{8})');

/// One note.
@immutable
class ArchiveNote {
  /// Reads the row [raw].
  new(this.raw);

  /// The row as the PC sent it, which the kept copy stores.
  final Json raw;

  /// The first 8 characters of its id.
  String get id => str(raw, 'id');

  /// Its whole text.
  String get text => str(raw, 'text');

  /// One of [kNoteStatuses].
  String get status => str(raw, 'status', 'todo');

  /// Whether it still waits for work.
  bool get open => kNoteStatuses.indexOf(status) < 2;

  /// One of [kNotePriorities].
  String get priority => str(raw, 'priority', 'medium');

  /// `owner/name`, or '' for none.
  String get repo => str(raw, 'repo');

  /// Whether kuhy wrote it.
  bool get mine => str(raw, 'by') == 'kuhy';

  /// What closed it.
  String get evidence => str(raw, 'evidence');

  /// The id of the note that took this one in, or null.
  String? get into => _merged.firstMatch(evidence)?.group(1);

  /// When it last changed.
  late final DateTime? updated = DateTime.tryParse(str(raw, 'updated'));

  /// Its first line that says something, without the markdown marks.
  late final String title = text
      .split('\n')
      .where((line) => !_image.hasMatch(line))
      .map((line) => line.replaceFirst(_marks, '').trim())
      .firstWhere((line) => line.isNotEmpty, orElse: () => id);

  /// What a search looks in, made at the first one.
  late final String _hay = _plain('$id $repo $text');

  /// The same note with the fields of [now] in place of its own.
  ArchiveNote changed(Json now) => ArchiveNote({...raw, ...now});
}

/// The pictures the line [text] links.
List<NoteImage> imagesOf(String text) => [
  for (final m in _image.allMatches(text)) NoteImage(m.group(1)!, m.group(2)!),
];

/// What the page shows.
@immutable
class ArchiveQuery {
  /// Creates the query; nothing set is every note.
  const new({
    this.q = '',
    this.statuses = const {},
    this.priority,
    this.repo = '',
    this.mine = false,
  });

  /// The search.
  final String q;

  /// The statuses to keep; none is all.
  final Set<String> statuses;

  /// The one priority to keep.
  final String? priority;

  /// The one repo to keep, '' for all.
  final String repo;

  /// Only what kuhy wrote.
  final bool mine;

  /// Whether the filter sheet holds something back.
  bool get filtered => priority != null || repo.isNotEmpty || mine;

  /// Whether it keeps every note.
  bool get isEmpty => q.isEmpty && statuses.isEmpty && !filtered;

  /// A copy; [priority] is a function so that null can be set.
  ArchiveQuery copyWith({
    String? q,
    Set<String>? statuses,
    String? Function()? priority,
    String? repo,
    bool? mine,
  }) => ArchiveQuery(
    q: q ?? this.q,
    statuses: statuses ?? this.statuses,
    priority: priority == null ? this.priority : priority(),
    repo: repo ?? this.repo,
    mine: mine ?? this.mine,
  );

  bool _keeps(ArchiveNote n) =>
      (statuses.isEmpty || statuses.contains(n.status)) &&
      (priority == null || priority == n.priority) &&
      (repo.isEmpty || repo == n.repo) &&
      (!mine || n.mine);
}

/// The notes of [all] that [q] keeps, in the order of [all]: those that hold
/// every typed word anywhere, else those whose title comes close. (Slips of
/// the finger looked for in the whole text took up to 5 s: 3.5 MB of notes.)
List<ArchiveNote> visibleNotes(List<ArchiveNote> all, ArchiveQuery q) {
  final kept = [
    for (final n in all)
      if (q._keeps(n)) n,
  ];
  final words = _plain(q.q).split(_space).where((w) => w.isNotEmpty).toList();
  if (words.isEmpty) return kept;
  final exact = [
    for (final n in kept)
      if (words.every(n._hay.contains)) n,
  ];
  if (exact.isNotEmpty) return exact;
  return fuzzyFilter(q.q, kept, (n) => [n.title, n.repo, n.id]);
}

final _space = RegExp(r'\s+');
const _accents = {
  'ą': 'a',
  'ć': 'c',
  'ę': 'e',
  'ł': 'l',
  'ń': 'n',
  'ó': 'o',
  'ś': 's',
  'ź': 'z',
  'ż': 'z',
};
final _accent = RegExp('[${_accents.keys.join()}]');

/// [text] in small letters without Polish accents.
String _plain(String text) =>
    text.toLowerCase().replaceAllMapped(_accent, (m) => _accents[m[0]]!);

/// A part of a note's text and the pictures it links, under it.
typedef NotePiece = ({String text, List<NoteImage> images});

/// About how many characters one piece holds.
const kPiece = 1500;

/// [text] in pieces, so that a long note (the longest has 700,000 characters)
/// is laid out only where it is looked at.
List<NotePiece> piecesOf(String text) {
  final out = <NotePiece>[];
  final held = StringBuffer();
  void close([List<NoteImage> images = const []]) {
    final piece = held.toString().trimRight();
    held.clear();
    if (piece.isEmpty && images.isEmpty) return;
    out.add((text: piece, images: images));
  }

  for (final line in text.split('\n')) {
    final images = imagesOf(line);
    if (images.isNotEmpty) {
      close(images);
      continue;
    }
    for (var at = 0; at == 0 || at < line.length; at += kPiece) {
      held.write(line.substring(at, min(at + kPiece, line.length)));
      if (held.length >= kPiece) close();
    }
    if (held.isNotEmpty) held.write('\n');
  }
  close();
  return out;
}

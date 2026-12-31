import 'dart:convert';
import 'dart:io';

import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/archive_store_base.dart';
import 'package:todo_implementer/sync/board_relay.dart';

/// A line that links a picture, as a note holds it.
const kPicture = '![](/home/kuhy/data/cloud/todo-images/3d6cd2ea-de63/1.png)';

/// The fixed "now" of the notes tests.
final archiveNow = DateTime(2026, 12, 31, 12);

/// One note JSON (`notes.schema.json#/$defs/note`).
Json noteJson(
  String id, {
  String text = 'Fix the door',
  String status = 'todo',
  String priority = 'medium',
  String repo = '',
  String updated = '2026-12-30T10:00:00',
  String by = 'kuhy',
  String evidence = '',
}) => {
  'id': id,
  'text': text,
  'status': status,
  'priority': priority,
  'repo': repo,
  'created': '2026-12-01T10:00:00',
  'updated': updated,
  'by': by,
  'evidence': evidence,
};

/// The stamp of a change made at [iso].
String stampOf(String iso) => '${iso}Z-0000-abc';

/// What the PC answers to `notes`: one page of changes.
RelayOk notesPage(
  List<Json> notes, {
  List<String> gone = const [],
  int left = 0,
  String at = '2026-12-30T10:00:00.000000',
}) => RelayOk({
  'stamp': stampOf(at),
  'left': left,
  'z': base64Encode(
    zlib.encode(utf8.encode(jsonEncode({'notes': notes, 'gone': gone}))),
  ),
});

/// A kept copy in memory.
class MemoryArchiveStore implements ArchiveStore {
  /// What is kept, null for nothing.
  Json? kept;

  /// How often it was written.
  int saves = 0;

  @override
  Future<Json?> load() async => kept;

  @override
  Future<void> save(Json copy) async {
    kept = copy;
    saves++;
  }
}

// Fakes of the /sdcard backup (ac034412-0): files in memory and a storage
// permission the test grants.
import 'dart:typed_data';

import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/uninstall_backup.dart';

/// `backup.json` and the draft images in memory.
class MemoryBackupFiles implements BackupFiles {
  /// What `backup.json` holds (null: no file).
  Json? json;

  /// The draft images.
  List<Uint8List> images = const [];

  /// Writes seen.
  int writes = 0;

  @override
  Future<Json?> read() async => json;

  @override
  Future<List<Uint8List>> readImages() async => images;

  @override
  Future<bool> write(Json data) async {
    writes++;
    json = data;
    return true;
  }

  @override
  Future<bool> writeImages(List<Uint8List> images) async {
    writes++;
    this.images = images;
    return true;
  }
}

/// A permission held once [held] is true; [ask] grants it when [grants].
class FakeAccess implements StorageAccess {
  /// The permission.
  FakeAccess({this.held = false, this.grants = true});

  /// Whether it is held.
  bool held;

  /// Whether the system page grants it.
  bool grants;

  /// Times the system page opened.
  int asked = 0;

  @override
  Future<bool> granted() async => held;

  @override
  Future<bool> ask() async {
    asked++;
    if (grants) held = true;
    return held;
  }
}

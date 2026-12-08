/// The phone's backup: files in [backupDir] on shared storage behind the
/// "All files access" permission (`MANAGE_EXTERNAL_STORAGE`), as the workout
/// app keeps its own. Desktop builds have no shared storage: their mirror is
/// off.
library;

import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:permission_handler/permission_handler.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/uninstall_backup_base.dart';

export 'package:todo_implementer/sync/uninstall_backup_base.dart';

/// The mirror this platform uses: on only on Android.
SdcardBackup platformSdcardBackup() => switch (backupDir) {
  final dir? when Platform.isAndroid => SdcardBackup(
    files: DirBackupFiles(baseDir: dir),
    access: const PermissionAccess(),
  ),
  _ => SdcardBackup.off(),
};

/// [BackupFiles] in one directory ([baseDir], tests pass a temporary one).
class DirBackupFiles implements BackupFiles {
  /// The files under [baseDir].
  new({required this.baseDir});

  /// The backup's directory.
  final String baseDir;

  String get _json => '$baseDir/backup.json';

  Directory get _images => Directory('$baseDir/newtask-draft');

  static int? _index(FileSystemEntity f) {
    final name = f.uri.pathSegments.last;
    return name.endsWith('.img') ? int.tryParse(name.split('.').first) : null;
  }

  /// Writes [bytes] beside [path], then renames: a kill mid-write leaves
  /// the old file.
  static Future<void> _atomic(String path, List<int> bytes) async {
    final part = File('$path.part');
    await part.writeAsBytes(bytes, flush: true);
    await part.rename(path);
  }

  @override
  Future<Json?> read() async {
    final f = File(_json);
    try {
      if (!f.existsSync()) {
        debugPrint('TodoImpl: no backup at $_json: nothing to restore');
        return null;
      }
      final node = jsonDecode(await f.readAsString());
      if (node is Json) return node;
      throw const FormatException('not an object');
    } on Object catch (e) {
      // A backup that exists but can't be read must never pass unnoticed.
      debugPrint('TodoImpl: BACKUP UNREADABLE at $_json: $e');
      return null;
    }
  }

  @override
  Future<bool> write(Json data) async {
    try {
      await Directory(baseDir).create(recursive: true);
      await _atomic(_json, utf8.encode(jsonEncode(data)));
      return true;
    } on Object catch (e) {
      debugPrint(
        'TodoImpl: BACKUP FAILED to $_json: $e: unsent tasks and the draft '
        'would be lost by an uninstall',
      );
      return false;
    }
  }

  @override
  Future<List<Uint8List>> readImages() async {
    try {
      if (!_images.existsSync()) return const [];
      final files = [
        for (final f in _images.listSync())
          if (f is File && _index(f) != null) f,
      ]..sort((a, b) => _index(a)!.compareTo(_index(b)!));
      return [for (final f in files) await f.readAsBytes()];
    } on Object catch (e) {
      debugPrint('TodoImpl: BACKUP IMAGES UNREADABLE in ${_images.path}: $e');
      return const [];
    }
  }

  @override
  Future<bool> writeImages(List<Uint8List> images) async {
    try {
      final dir = _images;
      await dir.create(recursive: true);
      for (var i = 0; i < images.length; i++) {
        await _atomic('${dir.path}/$i.img', images[i]);
      }
      for (final f in dir.listSync()) {
        final at = _index(f);
        if (at == null || at >= images.length) await f.delete();
      }
      return true;
    } on Object catch (e) {
      debugPrint('TodoImpl: BACKUP FAILED for draft images in $baseDir: $e');
      return false;
    }
  }
}

/// [StorageAccess] through permission_handler.
class PermissionAccess implements StorageAccess {
  /// The permission.
  const new();

  // coverage:ignore-start
  // Platform channel calls: the test host has no Android to answer them.
  @override
  Future<bool> granted() => Permission.manageExternalStorage.isGranted;

  @override
  Future<bool> ask() async =>
      (await Permission.manageExternalStorage.request()).isGranted;
  // coverage:ignore-end
}

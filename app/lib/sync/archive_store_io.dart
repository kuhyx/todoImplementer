import 'dart:io';

import 'package:path_provider/path_provider.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/archive_store_base.dart';
import 'package:todo_implementer/sync/pack_codec.dart';

export 'package:todo_implementer/sync/archive_store_base.dart';

/// The store this platform uses.
ArchiveStore platformArchiveStore() => FileArchiveStore();

/// The notes as one packed file. Not in the preferences: Android writes
/// their whole file again on each change.
class FileArchiveStore implements ArchiveStore {
  /// The store; [root] gives the directory (tests pass a temporary one).
  new({Future<Directory> Function()? root})
    : _root = root ?? getApplicationSupportDirectory;

  final Future<Directory> Function() _root;

  Future<String> _path() async => '${(await _root()).path}/archive.z';

  @override
  Future<Json?> load() async {
    try {
      final value = await unpacked(await File(await _path()).readAsString());
      return value is Json ? value : null;
    } on Object {
      return null; // none yet or damaged: read from the PC again
    }
  }

  @override
  Future<void> save(Json copy) async {
    try {
      final path = await _path();
      // Written beside, then renamed: a kill mid-write leaves the old file.
      final part = File('$path.part');
      await part.writeAsString(await keptText(copy, big: true), flush: true);
      await part.rename(path);
    } on Object {
      // A full disk costs the copy, never the live answer.
    }
  }
}

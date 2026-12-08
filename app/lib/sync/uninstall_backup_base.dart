/// The offline outbox and the add-task draft, mirrored outside the app
/// (ac034412-0, kuhy 2026-12-07: "make the phone resilient to losing data
/// when the app gets uninstalled"). An uninstall wipes the preferences and
/// the support directory; `/sdcard/TodoImpl/` stays, so the reinstalled app
/// gets the unsent tasks and notes and the half-written task back.
///
/// The folder follows the build's identity ([backupDir]): a test slot
/// (`SYNC_NAMESPACE=sandbox/slotN`, package com.kuhy.slotN) keeps its own
/// `/sdcard/TodoImpl-slotN`, so kuhy's app never merges a slot's test
/// tasks and sends them to his live board.
///
/// Plaintext on purpose (kuhy's answer, the workout app's trade-off): any
/// app holding storage access can read it. Only the outbox and the draft go
/// there: credentials and the passphrase are the shared utils card's, and
/// the device id stays new per install.
///
/// Nothing is written before the first [SdcardBackup.merge] of this install:
/// a fresh, empty store must never overwrite the richer backup it is about
/// to restore from.
library;

import 'dart:async';
import 'dart:convert';

import 'package:crdt_sync/crdt_sync.dart'
    show checkSyncNamespace, syncNamespace;
import 'package:flutter/foundation.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/local_copy.dart';

/// Where kuhy's own app keeps the backup on the phone.
const kBackupDir = '/sdcard/TodoImpl';

/// The backup folder of a build with sync [namespace] (the
/// `SYNC_NAMESPACE` define): [kBackupDir] for the production app,
/// `/sdcard/TodoImpl-<slot>` for `sandbox/<slot>`. Null when [namespace] is
/// invalid: no backup at all rather than kuhy's folder.
String? backupDirFor(String namespace) {
  try {
    final ns = checkSyncNamespace(namespace);
    return ns.isEmpty ? kBackupDir : '$kBackupDir-${ns.split('/').last}';
  } on Object catch (e) {
    debugPrint('TodoImpl: no uninstall backup: $e');
    return null;
  }
}

/// This build's backup folder (see [backupDirFor]).
final String? backupDir = backupDirFor(syncNamespace);

/// The backup's files (`backup.json` and `newtask-draft/<N>.img`).
abstract interface class BackupFiles {
  /// The parsed `backup.json`, or null when there is none or it is unreadable
  /// (logged, never thrown).
  Future<Json?> read();

  /// Replaces `backup.json` with [data]; false when it failed (logged).
  Future<bool> write(Json data);

  /// The draft's images, item N being `[Image #N+1]`; [] when none.
  Future<List<Uint8List>> readImages();

  /// Replaces the draft's images; false when it failed (logged).
  Future<bool> writeImages(List<Uint8List> images);
}

/// The "All files access" permission.
abstract interface class StorageAccess {
  /// Whether it is held (a pure query, never navigates).
  Future<bool> granted();

  /// Opens the system page that grants it; true once held.
  Future<bool> ask();
}

/// The draft store's raw side, for the merge (the text and the picks as
/// saved, and the images).
abstract interface class RawDrafts {
  /// The saved `{text, scope, picked, open}`, or null.
  Future<Json?> rawState();

  /// The saved images.
  Future<List<Uint8List>> rawImages();

  /// Puts [state] and [images] in place of the draft, not mirrored back.
  Future<void> restore(Json state, List<Uint8List> images);
}

/// Whether a draft [state] with [images] holds anything.
bool hasDraft(Json? state, List<Uint8List> images) =>
    images.isNotEmpty || (state != null && str(state, 'text').trim() != '');

/// The backup's items missing from [mine] (the request id compared, or the
/// whole `{kind, body}` for an item made before ids, as many times as they
/// appear), in their order, then [mine].
List<Json> mergeOutbox(List<Json> kept, List<Json> mine) {
  String keyOf(Json item) => switch (strOr(item, 'id')) {
    final id? => id,
    null => jsonEncode(item),
  };
  final left = <String, int>{};
  for (final m in mine) {
    left.update(keyOf(m), (n) => n + 1, ifAbsent: () => 1);
  }
  final missing = <Json>[];
  for (final k in kept) {
    final key = keyOf(k);
    final n = left[key] ?? 0;
    if (n > 0) {
      left[key] = n - 1;
    } else {
      missing.add(k);
    }
  }
  return [...missing, ...mine];
}

/// The mirror: [files] behind the [access] permission; [enabled] is false
/// off Android, where every call does nothing.
class SdcardBackup {
  /// Creates the mirror.
  new({required this.files, required this.access, this.enabled = true});

  /// The mirror of a platform with no backup (desktop, web, tests).
  new off()
    : files = const _NoFiles(),
      access = const _NoAccess(),
      enabled = false;

  /// Where the backup is kept.
  final BackupFiles files;

  /// The storage permission.
  final StorageAccess access;

  /// False off Android.
  final bool enabled;

  /// True while the backup is off for want of the permission (the board's
  /// banner shows then).
  final ValueNotifier<bool> missing = ValueNotifier(false);

  final _restored = StreamController<void>.broadcast();

  /// Fires when a merge put backup items into the local outbox.
  Stream<void> get restored => _restored.stream;

  LocalCopy? _local;
  RawDrafts? _drafts;
  bool _merged = false;
  Future<void>? _merging;
  List<Json> _outbox = const [];
  Json? _draft;
  Future<void> _writes = Future.value();
  Future<void>? _jsonPending;

  /// Whether this install merged with the backup (writes go out from then).
  bool get merged => _merged;

  /// Ties the mirror to the stores, then merges if the permission is held.
  Future<void> attach(LocalCopy local, RawDrafts? drafts) async {
    _local = local;
    _drafts = drafts;
    await recheck();
  }

  /// Asks the platform again (the app came back to the front); merges once
  /// the permission is held.
  Future<void> recheck() async {
    if (!enabled) return;
    final ok = await _granted();
    missing.value = !ok;
    if (ok && !_merged && _local != null) {
      await (_merging ??= merge().whenComplete(() => _merging = null));
    }
  }

  /// Opens the system page; the backup starts once it is granted.
  Future<void> ask() async {
    if (!enabled) return;
    try {
      await access.ask();
    } on Object catch (e) {
      debugPrint('TodoImpl: storage permission request failed: $e');
    }
    await recheck();
  }

  Future<bool> _granted() async {
    try {
      return await access.granted();
    } on Object catch (e) {
      debugPrint('TodoImpl: no storage permission answer ($e): no backup');
      return false;
    }
  }

  /// Folds the backup into the local stores and writes the result to both:
  /// the backup's unsent items not queued here go first; the local draft
  /// wins when it holds text or images.
  @visibleForTesting
  Future<void> merge() async {
    final local = _local;
    if (local == null) return;
    try {
      final kept = await files.read() ?? const <String, dynamic>{};
      final mine = local.outbox();
      final outbox = mergeOutbox(objs(kept, 'outbox'), mine);
      final drafts = _drafts;
      var state = await drafts?.rawState();
      var images = await drafts?.rawImages() ?? const <Uint8List>[];
      if (!hasDraft(state, images) && drafts != null) {
        final keptState = objOr(kept, 'draft');
        final keptImages = await files.readImages();
        if (hasDraft(keptState, keptImages)) {
          state = keptState;
          images = keptImages;
          await drafts.restore(keptState ?? {'text': ''}, keptImages);
        }
      }
      if (outbox.length != mine.length) await local.saveOutbox(outbox);
      _outbox = outbox;
      _draft = hasDraft(state, images) ? state : null;
      _merged = true;
      await _queueJson();
      await _queue(() => files.writeImages(_draft == null ? const [] : images));
      if (outbox.length != mine.length) _restored.add(null);
    } on Object catch (e) {
      debugPrint('TodoImpl: BACKUP MERGE FAILED: $e: the backup stays off');
    }
  }

  /// The outbox now holds [items].
  Future<void> writeOutbox(List<Json> items) async {
    if (!_merged) return;
    _outbox = items;
    await _queueJson();
  }

  /// The draft's text and picks are now [state] (null: no draft).
  Future<void> writeDraft(Json? state) async {
    if (!_merged) return;
    _draft = state;
    await _queueJson();
  }

  /// The draft's images are now [images].
  Future<void> writeDraftImages(List<Uint8List> images) async {
    if (!_merged) return;
    await _queue(() => files.writeImages(images));
  }

  Future<bool> _writeJson() {
    _jsonPending = null;
    return files.write({'version': 1, 'outbox': _outbox, 'draft': _draft});
  }

  /// Rewrites `backup.json` with the state at the time it runs: a rewrite
  /// still waiting covers every change made meanwhile (a keystroke each).
  Future<void> _queueJson() => _jsonPending ??= _queue(_writeJson);

  /// One write at a time, in order: two overlapping rewrites of one file
  /// could leave the older state last.
  Future<void> _queue(Future<bool> Function() write) {
    final next = _writes.then((_) async {
      try {
        await write();
      } on Object catch (e) {
        debugPrint('TodoImpl: BACKUP WRITE FAILED: $e');
      }
    });
    return _writes = next;
  }
}

class _NoFiles implements BackupFiles {
  const new();

  @override
  Future<Json?> read() async => null;

  @override
  Future<List<Uint8List>> readImages() async => const [];

  @override
  Future<bool> write(Json data) async => false;

  @override
  Future<bool> writeImages(List<Uint8List> images) async => false;
}

class _NoAccess implements StorageAccess {
  const new();

  @override
  Future<bool> ask() async => false;

  @override
  Future<bool> granted() async => false;
}

// ac034412-0: an uninstall wiped the offline outbox (tasks and notes never
// delivered) and the add-task draft. Both are now mirrored to
// /sdcard/TodoImpl/ and merged back into a reinstalled app's stores.
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/local_copy.dart';
import 'package:todo_implementer/sync/offline_relay.dart';
import 'package:todo_implementer/sync/uninstall_backup.dart';
import 'package:todo_implementer/ui/board/draft_images.dart';
import 'package:todo_implementer/ui/board/new_task_draft.dart';
import 'package:todo_implementer/ui/board/repo_chooser.dart';

import '../support/backup_fakes.dart';
import '../support/fakes.dart';
import '../support/scratch.dart';

Json _task(String title) => {
  'kind': 'new_task',
  'body': {
    'args': {'title': title, 'repo': 'kuhyx/demo'},
  },
};

Json _note(String text) => {
  'kind': 'task_send',
  'body': {'card': 'c1', 'text': text},
};

Uint8List _img(int b) => Uint8List.fromList([b, b]);

void main() {
  late SharedPreferences prefs;
  late MemoryBackupFiles files;
  late FakeAccess access;
  late SdcardBackup backup;
  late PrefsLocalCopy local;
  late PrefsNewTaskDrafts drafts;

  setUp(() async {
    SharedPreferences.setMockInitialValues({});
    prefs = await SharedPreferences.getInstance();
    files = MemoryBackupFiles();
    access = FakeAccess();
    backup = SdcardBackup(files: files, access: access);
    local = PrefsLocalCopy(prefs, mirror: backup.writeOutbox);
    drafts = PrefsNewTaskDrafts(images: PrefsDraftImages(), backup: backup);
  });

  test('[ac034412-0] merge: backup-only items first, none twice', () {
    final a = _task('A');
    final b = _note('B');
    final c = _task('C');
    expect(mergeOutbox([a, b], [b, c]), [a, b, c]);
    expect(mergeOutbox([a, a], [a]), [a, a]);
    expect(mergeOutbox([], [c]), [c]);
    expect(mergeOutbox([a], []), [a]);
  });

  test('[ac034412-0] nothing is written before the merge', () async {
    await backup.attach(local, drafts);
    expect(backup.missing.value, isTrue);
    expect(backup.merged, isFalse);
    await local.saveOutbox([_task('fresh')]);
    await drafts.saveState(const NewTaskDraft(text: 'x', picked: []));
    await drafts.saveImages([_img(1)]);
    await drafts.clear();
    expect(files.writes, 0);
    expect(files.json, isNull);
  });

  test('[ac034412-0] a reinstall gets the queue and the draft back', () async {
    files
      ..json = {
        'outbox': [_task('backup probe A'), _note('backup probe note')],
        'draft': {
          'text': 'draft probe B [Image #1] [Image #2]',
          'scope': 'some',
          'picked': ['kuhyx/demo'],
          'open': false,
        },
      }
      ..images = [_img(1), _img(2)];
    access.held = true;
    final restored = <void>[];
    final sub = backup.restored.listen(restored.add);
    await backup.attach(local, drafts);
    await pumpEventQueue();
    await sub.cancel();
    expect(backup.missing.value, isFalse);
    expect(local.outbox(), [
      _task('backup probe A'),
      _note('backup probe note'),
    ]);
    final back = await drafts.load();
    expect(back?.text, 'draft probe B [Image #1] [Image #2]');
    expect(back?.scope, RepoScope.some);
    expect(back?.picked, ['kuhyx/demo']);
    expect(back?.images, [_img(1), _img(2)]);
    expect(restored, hasLength(1));
    expect(objs(files.json!, 'outbox'), hasLength(2));
  });

  test('[ac034412-0] the local draft wins; the queue is merged', () async {
    files
      ..json = {
        'outbox': [_task('old queued')],
        'draft': {'text': 'older draft', 'picked': <String>[]},
      }
      ..images = [_img(9)];
    await local.saveOutbox([_task('mine')]);
    await drafts.saveState(
      const NewTaskDraft(text: 'local draft C', picked: []),
    );
    await backup.attach(local, drafts);
    expect(files.writes, 0);
    access.held = true;
    await backup.recheck();
    expect((await drafts.load())?.text, 'local draft C');
    expect((await drafts.load())?.images, isEmpty);
    expect(local.outbox(), [_task('old queued'), _task('mine')]);
    expect(str(objOr(files.json!, 'draft')!, 'text'), 'local draft C');
    expect(files.images, isEmpty);
  });

  test('[ac034412-0] every save and a sent task mirror out', () async {
    access.held = true;
    await backup.attach(local, drafts);
    expect(files.json, {'version': 1, 'outbox': <Json>[], 'draft': null});
    await local.saveOutbox([_task('backup probe A')]);
    expect(objs(files.json!, 'outbox'), [_task('backup probe A')]);
    await drafts.saveState(
      const NewTaskDraft(text: 'draft probe B', picked: ['kuhyx/demo']),
    );
    await drafts.saveImages([_img(1), _img(2)]);
    expect(str(objOr(files.json!, 'draft')!, 'text'), 'draft probe B');
    expect(objs(files.json!, 'outbox'), hasLength(1));
    expect(files.images, hasLength(2));
    await drafts.clear();
    expect(files.json!['draft'], isNull);
    expect(files.images, isEmpty);
    // The outbox drains: the backup's queue empties with it.
    await local.saveOutbox(const []);
    expect(objs(files.json!, 'outbox'), isEmpty);
  });

  test('[ac034412-0] keystrokes share one waiting rewrite', () async {
    access.held = true;
    await backup.attach(local, drafts);
    final before = files.writes;
    await Future.wait([
      for (var i = 1; i <= 5; i++)
        backup.writeDraft({'text': 'x' * i, 'picked': <String>[]}),
    ]);
    expect(files.writes - before, lessThan(5));
    expect(str(objOr(files.json!, 'draft')!, 'text'), 'xxxxx');
  });

  test('[ac034412-0] a slot build never shares kuhy\'s backup folder', () {
    expect(backupDirFor(''), '/sdcard/TodoImpl');
    expect(backupDirFor('sandbox/slot4'), '/sdcard/TodoImpl-slot4');
    expect(backupDirFor('sandbox/slot4'), isNot(backupDirFor('')));
    expect(backupDirFor('sandbox/slot5'), isNot(backupDirFor('sandbox/slot4')));
    // A bad namespace means no backup, never the production folder.
    expect(backupDirFor('prod'), isNull);
    expect(backupDirFor('sandbox/../TodoImpl'), isNull);
    // The test host builds with no SYNC_NAMESPACE: the production folder.
    expect(backupDir, kBackupDir);
  });

  test('[ac034412-0] off Android the backup does nothing', () async {
    final off = platformSdcardBackup();
    expect(off.enabled, isFalse);
    await off.attach(local, drafts);
    await off.ask();
    await off.recheck();
    await off.writeOutbox([_task('x')]);
    expect(off.missing.value, isFalse);
    expect(off.merged, isFalse);
    expect(SdcardBackup.off().files, isA<BackupFiles>());
  });

  test('[ac034412-0] a refused or failing permission keeps it off', () async {
    access.grants = false;
    await backup.attach(local, drafts);
    await backup.ask();
    expect(access.asked, 1);
    expect(backup.missing.value, isTrue);
    final broken = SdcardBackup(files: files, access: _Throwing());
    await broken.attach(local, drafts);
    await broken.ask();
    expect(broken.missing.value, isTrue);
    expect(files.writes, 0);
  });

  test('[ac034412-0] a granted ask merges at once', () async {
    files.json = {
      'outbox': [_task('queued')],
    };
    await backup.attach(local, drafts);
    await backup.ask();
    expect(backup.missing.value, isFalse);
    expect(local.outbox(), [_task('queued')]);
  });

  test('[ac034412-0] a restored queue shows on the board at once', () async {
    await prefs.setString('local.board', jsonEncode(boardJson([card('c1')])));
    final relay = OfflineRelay(FakeRelay(), local, restored: backup.restored);
    final seen = <Board>[];
    final sub = relay.boards().listen(seen.add);
    await pumpEventQueue();
    files.json = {
      'outbox': [_task('backup probe A')],
    };
    access.held = true;
    await backup.attach(local, drafts);
    await pumpEventQueue();
    await sub.cancel();
    expect(seen.last.tasks.map((t) => t.title), contains('backup probe A'));
  });

  test(
    '[ac034412-0] while the live board flows, a restored queue goes out',
    () async {
      final inner = FakeRelay();
      final relay = OfflineRelay(inner, local, restored: backup.restored);
      final sub = relay.boards().listen((_) {});
      await pumpEventQueue();
      inner.push(boardJson([card('c1')]));
      await pumpEventQueue();
      files.json = {
        'outbox': [_task('backup probe A')],
      };
      access.held = true;
      await backup.attach(local, drafts);
      await pumpEventQueue();
      await sub.cancel();
      expect(inner.sent.where((s) => s.$1 == 'new_task'), hasLength(1));
      expect(local.outbox(), isEmpty);
      expect(objs(files.json!, 'outbox'), isEmpty);
    },
  );

  group('[ac034412-0] the files on disk', () {
    late Directory dir;

    setUp(() => dir = scratchDir('sdcard'));
    tearDown(() => dir.deleteSync(recursive: true));

    test('backup.json and the images round-trip', () async {
      final disk = DirBackupFiles(baseDir: '${dir.path}/TodoImpl');
      expect(await disk.read(), isNull);
      expect(await disk.readImages(), isEmpty);
      expect(await disk.write({'outbox': <Json>[], 'draft': null}), isTrue);
      expect(await disk.read(), {'outbox': <Json>[], 'draft': null});
      expect(await disk.writeImages([_img(1), _img(2), _img(3)]), isTrue);
      expect(await disk.writeImages([_img(4), _img(5)]), isTrue);
      expect(await disk.readImages(), [_img(4), _img(5)]);
      final names = Directory(
        '${dir.path}/TodoImpl/newtask-draft',
      ).listSync().map((f) => f.uri.pathSegments.last).toList()..sort();
      expect(names, ['0.img', '1.img']);
    });

    test(
      'an unreadable or unwritable backup is logged, never thrown',
      () async {
        File('${dir.path}/backup.json').writeAsStringSync('{oops');
        final disk = DirBackupFiles(baseDir: dir.path);
        expect(await disk.read(), isNull);
        File('${dir.path}/backup.json').writeAsStringSync('[1]');
        expect(await disk.read(), isNull);
        File('${dir.path}/file').writeAsStringSync('');
        final blocked = DirBackupFiles(baseDir: '${dir.path}/file/under');
        expect(await blocked.write({}), isFalse);
        expect(await blocked.writeImages([_img(1)]), isFalse);
        Directory('${dir.path}/newtask-draft').createSync();
        File('${dir.path}/newtask-draft/0.img').createSync();
        Process.runSync('chmod', ['000', '${dir.path}/newtask-draft/0.img']);
        if (await disk.readImages() case final got when got.isNotEmpty) {
          // Root reads anything: nothing to check there.
          expect(got.single, isEmpty);
        }
      },
    );
  });

  test('[ac034412-0] a failing merge leaves the backup off', () async {
    files.json = {
      'outbox': [_task('A')],
    };
    access.held = true;
    final failing = _FailingCopy();
    await backup.attach(failing, null);
    expect(backup.merged, isFalse);
    await backup.writeOutbox([_task('B')]);
    expect(files.writes, 0);
  });
}

class _Throwing implements StorageAccess {
  @override
  Future<bool> ask() => Future.error(StateError('no channel'));

  @override
  Future<bool> granted() => Future.error(StateError('no channel'));
}

class _FailingCopy implements LocalCopy {
  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);

  @override
  List<Json> outbox() => const [];

  @override
  Future<void> saveOutbox(List<Json> items) =>
      Future.error(StateError('disk full'));
}

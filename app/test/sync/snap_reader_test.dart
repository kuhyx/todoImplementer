// A node follows the PC by its deltas, whatever was missed meanwhile.
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/local_copy.dart';

import '../support/relay_db.dart';

void main() {
  late RelayDb db;

  setUp(() {
    db = RelayDb()..pack('board', {'n': 0, 'keep': 'x'});
  });

  test('one move costs one small read; the same rev costs none', () async {
    final snaps = db.reader();
    expect(await snaps.read('board'), {'n': 0, 'keep': 'x'});
    expect(db.asked, ['rev', 'pack/board']);
    db.asked.clear();
    final rev = db.delta('board', setN(1));
    final now = await snaps.read('board', known: rev);
    expect(now, {'n': 1, 'keep': 'x'});
    expect(db.asked, ['delta/board/r000000002']);
    expect(await snaps.read('board', known: rev), same(now));
    expect(db.asked, hasLength(1));
    expect(await snaps.read('board'), same(now));
    expect(db.asked.last, 'rev');
  });

  test('missed moves come in one read, too many as the pack', () async {
    final snaps = db.reader();
    await snaps.read('board');
    for (var n = 1; n <= 5; n++) {
      db.delta('board', setN(n));
    }
    db.asked.clear();
    expect((await snaps.read('board', known: 6))!['n'], 5);
    expect(db.asked, ['rev', 'delta/board']);
    db
      ..pack('board', {'n': 6})
      ..delta('board', setN(7));
    db.asked.clear();
    expect(await snaps.read('board', known: 8), {'n': 7});
    expect(db.asked, ['rev', 'pack/board', 'delta/board']);
  });

  test('a delta of another value or a damaged one is never applied', () async {
    for (final (was, z) in [('other', null), (null, 'AAAA')]) {
      final snaps = db.reader();
      await snaps.read('board');
      final rev = db.delta('board', setN(9), was: was, z: z);
      final seen = await snaps.read('board', known: rev);
      expect(seen!['n'], isNot(9));
      db.pack('board', {'n': 10});
      expect(await snaps.read('board', known: rev + 1), {'n': 10});
    }
  });

  test('a counter that went back is a new tree', () async {
    db.pack('board', {'n': 1});
    final snaps = db.reader();
    await snaps.read('board');
    (db.tree['rev'] as Json)['board'] = 0;
    db.pack('board', {'n': 2});
    expect(await snaps.read('board', known: 1), {'n': 2});
  });

  test('a node never written is null, and two reads take turns', () async {
    final snaps = db.reader();
    expect(await snaps.read('usage'), isNull);
    expect(snaps.kept('usage'), isNull);
    final both = await Future.wait([snaps.read('board'), snaps.read('board')]);
    expect(both.first, same(both.last));
    expect(db.asked.where((p) => p == 'pack/board'), hasLength(1));
    db.up = false;
    await expectLater(snaps.read('board'), throwsA(anything));
    db.up = true;
    expect(await snaps.read('board'), same(both.first));
  });

  test('after a restart the kept copy goes on by deltas', () async {
    SharedPreferences.setMockInitialValues({
      'local.board': '{"n": -1}',
      'local.snap.sessions': '{"n": -2}',
    });
    final prefs = await SharedPreferences.getInstance();
    final first = db.reader(PrefsLocalCopy(prefs));
    // What an app from before 2026-12-24 kept shows until the first read.
    expect(first.kept('board'), {'n': -1});
    expect(PrefsLocalCopy(prefs).snapshot('sessions'), {'n': -2});
    await first.read('board');
    await pumpEventQueue();
    expect(prefs.getString('local.board'), isNull);

    db.delta('board', setN(1));
    db.asked.clear();
    final second = db.reader(PrefsLocalCopy(prefs));
    expect(second.kept('board'), {'n': 0, 'keep': 'x'});
    expect(await second.read('board'), {'n': 1, 'keep': 'x'});
    expect(db.asked, ['rev', 'delta/board']);
  });

  test('a full disk costs the copy, not the answer', () async {
    final snaps = db.reader(MemoryCopy(full: true));
    expect((await snaps.read('board'))!['n'], 0);
  });

  test('copies wait for the gap or the flush, and read back at once', () async {
    SharedPreferences.setMockInitialValues({'local.kept.board': 'damaged'});
    final prefs = await SharedPreferences.getInstance();
    var now = DateTime(2026);
    final copy = PrefsLocalCopy(prefs, gap: kKeepGap, clock: () => now);
    expect(copy.board(), isNull);
    await copy.saveSnap('board', (rev: 3, id: 'a', value: {'n': 3}));
    await copy.saveDetail('c1', {'t': 'x'}, stamp: 5);
    expect(prefs.getString('local.kept.board'), 'damaged');
    expect(copy.board(), {'n': 3});
    expect(copy.detail('c1'), {'t': 'x'});
    expect(copy.stamp('c1'), 5);
    now = now.add(kKeepGap);
    await copy.saveSnapshot('tokens:', {'a': 1});
    final fresh = PrefsLocalCopy(prefs);
    final board = fresh.snap('board')!;
    expect((board.rev, board.id), (3, 'a'));
    expect(board.value, {'n': 3});
    expect(fresh.detail('c1'), {'t': 'x'});
    expect(fresh.snapshot('tokens:'), {'a': 1});
    await copy.saveSnapshot('tokens:', {'a': 2});
    await copy.flush();
    expect(PrefsLocalCopy(prefs).snapshot('tokens:'), {'a': 2});
  });
}

// T2603: the on-device copy behind OfflineRelay: a byte budget (the web
// build's localStorage holds about 5 MB) and corrupt saved data.
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:todo_implementer/sync/local_copy.dart';

void main() {
  late SharedPreferences prefs;

  setUp(() async {
    SharedPreferences.setMockInitialValues({});
    prefs = await SharedPreferences.getInstance();
  });

  test('[T2603] the details stay under the storage budget', () async {
    final copy = PrefsLocalCopy(prefs, budget: 100);
    await copy.saveDetail('old', {'t': 'a' * 40}, stamp: 1);
    await copy.saveDetail('mid', {'t': 'b' * 40}, stamp: 1);
    await copy.saveDetail('new', {'t': 'c' * 40}, stamp: 1);
    await copy.saveDetail('huge', {'t': 'd' * 400}, stamp: 1);
    await copy.flush();
    final fresh = PrefsLocalCopy(prefs, budget: 100);
    expect(fresh.detail('old'), isNull);
    expect(fresh.detail('huge'), isNull);
    expect(fresh.detail('mid'), isNotNull);
    expect(fresh.detail('new'), isNotNull);
    expect(fresh.stamp('new'), 1);
  });

  test('a detail let go for room keeps its stamp', () async {
    final copy = PrefsLocalCopy(prefs, budget: 100);
    await copy.saveDetail('old', {'t': 'a' * 40}, stamp: 3);
    await copy.saveDetail('bare', {'t': 'b' * 40});
    await copy.saveDetail('mid', {'t': 'c' * 40}, stamp: 4);
    await copy.saveDetail('new', {'t': 'd' * 40}, stamp: 5);
    await copy.flush();
    final fresh = PrefsLocalCopy(prefs, budget: 100);
    expect(
      [
        for (final c in ['old', 'bare', 'mid', 'new']) fresh.stamp(c),
      ],
      [3, -1, 4, 5],
    );
    expect((fresh.detail('old'), fresh.detail('bare')), (null, null));
    // Read again, it takes its room back from the oldest one.
    await fresh.saveDetail('old', {'t': 'a' * 40}, stamp: 6);
    expect((fresh.stamp('old'), fresh.detail('old')?.length), (6, 1));
    expect((fresh.stamp('mid'), fresh.detail('mid')), (4, null));
    expect(fresh.detail('new'), isNotNull);
  });

  test('copies go to the disk once a gap, and when hidden', () async {
    var now = DateTime(2026);
    final copy = PrefsLocalCopy(prefs, gap: kKeepGap, clock: () => now);
    PrefsLocalCopy disk() => PrefsLocalCopy(prefs);
    Future<void> save(int n) =>
        copy.saveSnap('board', (rev: n, id: 'b$n', value: {'n': n}));
    await save(1);
    await copy.saveDetail('c1', {'t': 1}, stamp: 1);
    expect((copy.snap('board')!.rev, copy.stamp('c1')), (1, 1));
    expect((disk().board(), disk().stamp('c1')), (null, null));
    await copy.flush();
    expect((disk().snap('board')!.rev, disk().stamp('c1')), (1, 1));
    now = now.add(kKeepGap);
    await save(2);
    expect(disk().board(), {'n': 2});
  });

  test('two flushes at once leave the newest value', () async {
    final copy = PrefsLocalCopy(prefs, gap: kKeepGap);
    Future<void> save(int n) => copy.saveSnap('sessions', (
      rev: n,
      id: 's$n',
      value: {'n': n, 'pad': 'x' * (n == 1 ? 900000 : 1)},
    ));
    await save(1);
    final slow = copy.flush();
    await save(2);
    await [slow, copy.flush()].wait;
    expect(PrefsLocalCopy(prefs).snap('sessions')!.rev, 2);
  });

  test('an index that names a lost detail has no stamp for it', () async {
    final copy = PrefsLocalCopy(prefs);
    await copy.saveDetail('c1', {'t': 1}, stamp: 7);
    await prefs.remove('local.detail.c1');
    expect(PrefsLocalCopy(prefs).stamp('c1'), isNull);
  });

  test('[T2603] a corrupt saved copy reads as nothing', () async {
    SharedPreferences.setMockInitialValues({
      'local.board': '{oops',
      'local.detail.c1': '[1]',
      'local.details': '{"c1": "x"}',
    });
    final copy = PrefsLocalCopy(await SharedPreferences.getInstance());
    expect(copy.board(), isNull);
    expect(copy.detail('c1'), isNull);
    expect(copy.stamp('c1'), isNull);
  });
}

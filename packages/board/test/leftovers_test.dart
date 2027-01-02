import 'dart:io';

import 'package:board/src/watch/leftovers.dart';
import 'package:test/test.dart';

import 'fake_pc.dart';

const double _now = 1000000;

void main() {
  late FakePc pc;
  late String root;
  setUp(() {
    pc = FakePc.make();
    root = '${pc.top}/disk';
  });

  void age(String path, double seconds) =>
      Process.runSync('touch', ['-d', '@${(_now - seconds).round()}', path]);

  /// A temp folder in which nothing was written for [seconds].
  String folder(String name, double seconds) {
    final path = '$root/$name';
    File('$path/compiler/output.dill').createSync(recursive: true);
    for (final part in ['/compiler/output.dill', '/compiler', '']) {
      age('$path$part', seconds);
    }
    return path;
  }

  /// A process that names what it is given.
  void process(int id, {String words = 'dart', String? cwd, String? file}) {
    final path = '${pc.proc}/$id';
    Directory('$path/fd').createSync(recursive: true);
    File('$path/cmdline').writeAsStringSync(words.replaceAll(' ', '\x00'));
    File('$path/maps').writeAsStringSync('');
    Link('$path/cwd').createSync(cwd ?? pc.top);
    if (file != null) Link('$path/fd/3').createSync(file);
  }

  int disk() => sweepDisk(root, _now, proc: pc.proc);
  bool isThere(String path) => Directory(path).existsSync();

  test(
    'a dead folder goes after the grace; a used one and a young one stay',
    () {
      final dead = folder('flutter_tools.AB', kGrace + 60);
      final used = folder('flutter_tools.ABC', kGrace + 60);
      final young = folder('flutter_tools.YOUNG', kGrace - 60);
      process(100, words: 'frontend_server --output-dill $used/output.dill');
      expect(disk(), 1);
      expect([dead, used, young].map(isThere), [false, true, true]);
    },
  );

  test('a fresh file deep inside keeps the folder', () {
    final busy = folder('flutter_tools.BUSY', kGrace + 60);
    age('$busy/compiler/output.dill', 10);
    expect(disk(), 0);
    expect(isThere(busy), isTrue);
  });

  test('a link that leads nowhere or to a fresh file keeps nothing', () {
    final dead = folder('flutter_tools.LINK', kGrace + 60);
    final fresh = File('${pc.top}/fresh')..writeAsStringSync('mine');
    Link('$dead/a').createSync('/nowhere');
    Link('$dead/b').createSync(fresh.path);
    age(dead, kGrace + 60);
    expect(disk(), 1);
    expect(fresh.readAsStringSync(), 'mine');
  });

  test('a stale folder goes even while a hung process names it', () {
    final hung = folder('flutter_tools.HUNG', kStale + 60);
    process(100, words: 'flutter_tester $hung/x.dill');
    expect(disk(), 1);
    expect(isThere(hung), isFalse);
  });

  test('an open file and the working folder count as use', () {
    final open = folder('flutter_tools.FD', kGrace + 60);
    process(100, file: '$open/compiler/output.dill');
    process(101, cwd: folder('flutter_tools.CWD', kGrace + 60));
    expect(disk(), 0);
  });

  test('a folder of somebody else and a missing root are left', () {
    expect(disk(), 0);
    final other = folder('workout_app_test_X', kStale + 60);
    expect(disk(), 0);
    expect(isThere(other), isTrue);
  });

  test('a folder in the RAM goes at once when its run is gone', () {
    final dead = folder('todoimpl-test.7.AAAAAA', 1);
    final live = folder('todoimpl-test.100.BBBBBB', 1);
    final orphan = folder('todoimpl-test.8.CCCCCC', 1);
    final other = folder('somebody-else', 1);
    process(100);
    process(101, words: 'frontend_server $orphan/flutter_tools.X/output.dill');
    expect(sweepRam(root, proc: pc.proc), 1);
    expect([dead, live, orphan, other].map(isThere), [false, true, true, true]);
  });

  test('both are swept beside the other work', () async {
    final dead = folder('flutter_tools.DEAD', kGrace + 60);
    final ram = folder('todoimpl-test.7.AAAAAA', 1);
    await sweepBoth(root, _now, ram: root, proc: pc.proc);
    expect([dead, ram].map(isThere), [false, false]);
  });
}

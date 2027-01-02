import 'dart:io';

import 'package:board/src/files.dart';
import 'package:board/src/runs/sweep.dart';
import 'package:test/test.dart';

import 'world.dart';

void main() {
  test('one call of the sweep ends within 45 s (bb677886)', () {
    expect(callBudget('20'), const Duration(seconds: 20));
    expect(callBudget('0.5'), const Duration(milliseconds: 500));
    expect(callBudget('45'), kLongestCall);
    expect(() => callBudget('200'), throwsFormatException);
    expect(() => callBudget('soon'), throwsFormatException);
  });

  late World world;
  late String clone;
  late List<String> said;
  final old = DateTime.now().subtract(const Duration(days: 3));

  String run(String card, {String stage = 'shipped', DateTime? updated}) {
    final path = '${world.root}/$card';
    writeJson('$path/state.json', {
      'stage': stage,
      'updated': (updated ?? old).millisecondsSinceEpoch / 1000,
    });
    return path;
  }

  /// A worktree of the demo repo on the branch `todo/CARD`.
  String tree(String folder, String card, {bool isLanded = true}) {
    world.git(clone, [
      ...['worktree', 'add', '-q', '-b', 'todo/$card', folder, 'origin/main'],
    ]);
    if (!isLanded) {
      world
        ..write('$folder/work.txt', card)
        ..git(folder, ['add', '-A'])
        ..git(folder, ['commit', '-qm', 'work']);
    }
    return folder;
  }

  Future<int> sweep({bool apply = true, int seconds = 60, String? after}) {
    said = [];
    return sweepRuns(
      world.env,
      root: world.root,
      apply: apply,
      budget: Duration(seconds: seconds),
      after: after,
      say: (line) => said.add('$line'),
    );
  }

  bool isThere(String path) => FileSystemEntity.typeSync(path) != .notFound;
  List<String> branches() =>
      world.git(clone, ['branch', '--format=%(refname:short)']).split('\n');

  setUp(() {
    world = World()..script('bin/systemctl', 'exit 3');
    clone = world.repo(commands: {}, files: {'.gitignore': 'build/\n'});
  });
  tearDown(() => world.delete());

  test('a call goes on after the run that the last one named', () async {
    for (final name in ['card0001', 'card0002', 'card0003']) {
      tree('${run(name)}/wt', name);
    }
    bool isNamed(String name) => said.any((line) => line.contains(name));
    expect(await sweep(apply: false, after: 'card0001'), 0);
    expect([isNamed('card0001'), isNamed('card0003')], [false, true]);
    expect(await sweep(apply: false, seconds: 0, after: 'card0002'), kAgain);
    expect(said.single, endsWith('run it again with --after card0002'));
    expect(await sweep(apply: false, after: 'gone'), 0);
    expect(isNamed('card0001'), isTrue);
  });

  test('a resting run loses what landed, its work stays', () async {
    final done = run('card0001');
    tree('$done/wt', 'done');
    final ahead = run('card0002');
    tree('$ahead/wt', 'ahead', isLanded: false);
    final dirty = run('card0003', stage: 'failed');
    tree('$dirty/wt', 'dirty');
    world
      ..write('$dirty/wt/new.txt', 'x')
      ..write('$done/venv/pyvenv.cfg', '')
      ..write('$done/shots/a.png', '')
      ..write('$done/wt.stream.jsonl', '');
    expect(await sweep(apply: false), 0);
    expect(said, [
      'would remove $done/wt',
      'would remove $done/venv',
      'would delete branch todo/done (card0001)',
      'would remove $ahead/wt',
      'kept branch todo/ahead (card0002): commits no remote has',
      'skipped $dirty/wt: uncommitted changes',
      '3 runs looked at',
    ]);
    expect(isThere('$done/venv') && isThere('$done/wt'), isTrue);
    expect(await sweep(), 0);
    expect(said.first, 'removed $done/wt');
    expect([isThere('$done/wt'), isThere('$done/venv')], [false, false]);
    expect(isThere('$done/shots/a.png'), isTrue);
    expect(isThere('$done/wt.stream.jsonl'), isTrue);
    expect(File('$dirty/wt/new.txt').existsSync(), isTrue);
    expect(branches(), unorderedEquals(['main', 'todo/ahead', 'todo/dirty']));
  });

  test('a run that works, waits or is open stays', () async {
    final works = run('card0001', stage: 'implementing');
    final waits = run('card0002');
    world.write('$waits/inbox.json', '[]');
    final busy = run('card0003');
    for (final (path, name) in [(works, 'a'), (waits, 'b'), (busy, 'c')]) {
      tree('$path/wt', name);
    }
    final process = await Process.start('sleep', [
      '60',
    ], workingDirectory: '$busy/wt');
    addTearDown(process.kill);
    expect(await sweep(), 0);
    expect(said, [
      'left card0002: inbox.json waits',
      'left card0003: a live process works in it',
      '3 runs looked at',
    ]);
    for (final path in [works, waits, busy]) {
      expect(isThere('$path/wt/CLAUDE.md'), isTrue);
    }
  });

  test('a clone goes only when a remote has all its commits', () async {
    final path = run('card0001');
    for (final name in ['clean', 'ahead', 'stashed']) {
      world
        ..git(world.top, ['clone', '-q', '${world.top}/remotes/demo.git', name])
        ..write('${world.top}/$name/build/out', 'x');
      Directory('$path/lab').createSync();
      Directory('${world.top}/$name').renameSync('$path/lab/$name');
    }
    world
      ..git('$path/lab/ahead', ['commit', '-q', '--allow-empty', '-m', 'mine'])
      ..write('$path/lab/stashed/CLAUDE.md', 'mine')
      ..git('$path/lab/stashed', ['stash', '-q'])
      ..write('$path/lab/app.apk', 'x')
      ..write('$path/inbox/his.apk', 'x');
    final fresh = run('card0002', updated: DateTime.now());
    world.write('$fresh/lab/node_modules/a', '');
    expect(await sweep(), 0);
    expect(said, contains('skipped $path/lab/ahead: commits no remote has'));
    expect(said, contains('skipped $path/lab/stashed: a stash'));
    expect(isThere('$path/lab/clean'), isFalse);
    expect(isThere('$path/lab/app.apk'), isFalse);
    expect(isThere('$path/inbox/his.apk'), isTrue);
    for (final name in ['ahead', 'stashed']) {
      expect(isThere('$path/lab/$name/.git'), isTrue);
      expect(isThere('$path/lab/$name/build'), isFalse);
    }
    expect(isThere('$fresh/lab/node_modules/a'), isTrue);
  });

  test('a part that stopped halfway rests with its umbrella', () async {
    final over = run('aaaa0001-0');
    final works = run('bbbb0001-0', stage: 'working');
    for (final (umbrella, card) in [(over, 'aaaa0002'), (works, 'bbbb0002')]) {
      run('${umbrella.split('/').last}/children/$card', stage: 'implementing');
      tree('$umbrella/children/$card/wt', card);
    }
    expect(await sweep(), 0);
    expect(isThere('$over/children/aaaa0002/wt'), isFalse);
    expect(isThere('$works/children/bbbb0002/wt'), isTrue);
  });

  test('the worktrees of the night lose their build output', () async {
    final night = tree('${world.root}/nolimit/demo', 'night');
    world.write('$night/build/out', 'x');
    expect(await sweep(), 0);
    expect(isThere('$night/build'), isTrue);
    final index = world.git(night, ['rev-parse', '--git-path', 'index']);
    for (final path in [
      ...[night, index, '$night/build', '$night/CLAUDE.md'],
      ...['$night/.gitignore', '$night/.git'],
    ]) {
      world.run(world.top, ['touch', '-d', '3 days ago', path]);
    }
    expect(await sweep(seconds: 0), kAgain);
    expect(said.single, startsWith('budget spent'));
    expect(await sweep(), 0);
    expect(said.first, 'removed $night/build');
    expect(isThere('$night/CLAUDE.md'), isTrue);
  });
}

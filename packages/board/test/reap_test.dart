import 'dart:convert';
import 'dart:io';

import 'package:board/src/files.dart';
import 'package:board/src/runs/reap.dart';
import 'package:test/test.dart';

import 'world.dart';

void main() {
  // No helper of another test run may match.
  final card = '${'$pid'.padLeft(8, '0')}-0';
  late World world;
  late String run;

  void stage(String name) => writeJson('$run/state.json', {
    'stage': name,
    'updated':
        DateTime.now()
            .subtract(const Duration(days: 3))
            .millisecondsSinceEpoch /
        1000,
  });

  Future<Report> clean({bool apply = true}) =>
      Reaper(world.env, apply: apply).clean(run, ok: () => true);

  /// A process with the name [name] that waits for its input.
  Future<Process> start(
    String name, {
    List<String> words = const [],
    String? of,
    String session = 'gone',
    String script = 'read -r x',
  }) async {
    final tool = '${world.top}/$name';
    if (!File(tool).existsSync()) File('/bin/bash').copySync(tool);
    final process = await Process.start(
      tool,
      ['-c', script, name, ...words],
      workingDirectory: world.top,
      environment: {
        'TODOIMPL_CARD': of ?? card,
        'CLAUDE_CODE_SESSION_ID': session,
      },
    );
    addTearDown(() => process.kill(ProcessSignal.sigkill));
    return process;
  }

  bool lives(int id) => Directory('/proc/$id').existsSync();

  setUp(() {
    world = World()..script('bin/systemctl', 'exit 3');
    run = '${world.root}/$card';
    stage('done_manually');
  });
  tearDown(() => world.delete());

  test('the helpers that ended sessions left are stopped', () async {
    final left = [
      await start('chromium', words: ['--headless=new']),
      await start('flutter_tester'),
      await start('Xvfb', words: [':99']),
    ];
    stage('implementing');
    await clean();
    stage('shipped');
    await clean(apply: false);
    expect(left.every((process) => lives(process.pid)), isTrue);
    await clean();
    for (final process in left) {
      expect(await process.exitCode, -15);
    }
  });

  test('a window, a live session and another card keep theirs', () async {
    final alive = await start('claude');
    writeJson('${world.env['HOME']}/.claude/sessions/1.json', {
      'pid': alive.pid,
      'sessionId': 'alive',
      'kind': 'interactive',
    });
    final kept = [
      await start('chromium'),
      await start('unionfs'),
      await start('adb', words: ['--headless']),
      await start('flutter_tester', session: 'alive'),
      await start('flutter_tester', session: ''),
      await start('flutter_tester', of: 'ffffffff-9'),
    ];
    expect((await clean()).refused, isEmpty);
    await Future<void>.delayed(const Duration(milliseconds: 200));
    expect(kept.every((process) => lives(process.pid)), isTrue);
  });

  test('what a helper started without our names ends with it', () async {
    final helper = await start(
      'chromium',
      words: ['--headless'],
      script: r'env -i sleep 60 & echo $!; wait',
    );
    final below = int.parse(
      await helper.stdout
          .transform(utf8.decoder)
          .transform(const LineSplitter())
          .first,
    );
    await clean();
    expect(lives(below), isFalse);
  });

  test('only the units of its worktrees are stopped', () async {
    final folders = {
      'a.service': '$run/wt',
      'web.service': '!$run/wt-utils/web',
      'logs.service': '$run/logs',
      'other.service': '${world.root}/ffff0000-0/wt',
      'bare.service': '',
    };
    world
      ..write(
        '${world.top}/units',
        [for (final name in folders.keys) '$name loaded active running x\n']
            .join(),
      )
      ..write(
        '${world.top}/show',
        [
          for (final MapEntry(:key, :value) in folders.entries)
            'Id=$key\nWorkingDirectory=$value\n',
        ].join('\n'),
      )
      ..script('bin/systemctl', '''
echo "\$*" >> ${world.top}/calls
case "\$*" in
  *list-units*) cat ${world.top}/units ;;
  *show*) cat ${world.top}/show ;;
  *stop*) exit 1 ;;
esac''');
    List<String> calls() => File('${world.top}/calls').readAsLinesSync();
    await clean(apply: false);
    expect(calls(), hasLength(2));
    expect((await clean()).refused, isEmpty);
    expect(calls().last, '--user stop -- a.service web.service');
  });

  test('a branch goes when origin/main has its change', () async {
    final clone = world.repo(commands: {});
    void tree(String name, {bool isDetached = false}) {
      world
        ..git(clone, [
          ...['worktree', 'add', '-q'],
          ...isDetached ? ['--detach'] : ['-b', 'todo/$name'],
          ...['$run/wt-$name', 'origin/main'],
        ])
        ..write('$run/wt-$name/$name.txt', name)
        ..git('$run/wt-$name', ['add', '-A'])
        ..git('$run/wt-$name', ['commit', '-qm', name]);
    }

    tree('picked');
    tree('loose', isDetached: true);
    world
      ..change('demo', {'other.txt': 'first'})
      ..git(clone, ['cherry-pick', 'todo/picked'])
      ..git(clone, ['push', '-q', 'origin', 'main']);
    Directory('$run/wt-empty').createSync();
    final report = await clean();
    expect(report.removed, ['$run/wt-picked']);
    expect(report.branches, ['todo/picked']);
    expect(report.skipped, [
      '$run/wt-empty: not a worktree',
      '$run/wt-loose: commits on no branch',
    ]);
    expect(File('$run/wt-loose/loose.txt').existsSync(), isTrue);
  });

  test('a tag of the clone is no work, a read-only cache goes', () async {
    world.repo(commands: {});
    final bare = '${world.top}/remotes/demo.git';
    world.git(bare, ['tag', 'v1', 'main']);
    for (final name in ['came', 'own']) {
      final lab = '$run/lab/$name';
      world
        ..write('$run/lab/.keep', '')
        ..git(world.top, ['clone', '-q', bare, lab]);
    }
    world
      ..git('$run/lab/own', ['checkout', '-q', '--detach'])
      ..git('$run/lab/own', ['commit', '-q', '--allow-empty', '-m', 'mine'])
      ..git('$run/lab/own', ['tag', 'mine'])
      ..git('$run/lab/own', ['checkout', '-q', 'main'])
      ..write('$run/lab/cache/node_modules/a/b', 'x')
      ..run('$run/lab', ['chmod', '-R', 'a-w', 'cache/node_modules']);
    final report = await clean();
    expect(report.skipped, ['$run/lab/own: commits no remote has']);
    expect(Directory('$run/lab/came').existsSync(), isFalse);
    expect(Directory('$run/lab/cache/node_modules').existsSync(), isFalse);
  });
}

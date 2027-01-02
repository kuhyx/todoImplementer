import 'dart:io';

import 'package:board/src/flock.dart';
import 'package:board/src/queue/build_lock.dart';
import 'package:board/src/queue/lanes.dart';
import 'package:board/src/queue/room.dart';
import 'package:board/src/queue/ticket.dart';
import 'package:test/test.dart';

import 'world.dart';

const String _old = '2026-11-19 10:00:00';

void main() {
  late World world;
  late BuildLock lock;
  late String output;
  String path(int number) =>
      '${world.root}/$kQueue/${'$number'.padLeft(12, '0')}';
  String said() => File(output).readAsStringSync();

  /// A ticket; its owner lives when the result is held.
  Flock ticket(int number, String line, {bool isAlive = true}) {
    world.write(path(number), '$line\n');
    final file = Flock(path(number));
    if (isAlive) {
      expect(file.tryLock(), isTrue);
    } else {
      file.close();
    }
    addTearDown(file.close);
    return file;
  }

  void free(int megabytes) =>
      File('${world.top}/room').writeAsStringSync('$megabytes');

  Future<void> pause([int ms = 400]) =>
      Future<void>.delayed(Duration(milliseconds: ms));

  setUp(() {
    world = World();
    lock = BuildLock(world.env);
    output = '${world.top}/output';
    File(output).createSync();
  });
  tearDown(() => world.delete());

  test(
    'builds run in the order they came, as many as there are slots',
    () async {
      world.env['TODOIMPL_BUILD_SLOTS'] = '1';
      final order = <String>[];
      var live = 0;
      Future<void> build(String name) =>
          lock.held(name, 'make', output, () async {
            expect(++live, 1);
            order.add(name);
            expect(lock.holders(), startsWith('$name (make) since '));
            await pause(100);
            live--;
          });
      await Future.wait(['a', 'b', 'c'].map(build));
      expect(order, ['a', 'b', 'c']);
      expect(said(), contains('waiting for build lock held by '));
      expect(tickets(world.root), isEmpty);
      expect(lock.holders(), isEmpty);
    },
  );

  test('dead waiters do not count, a live one is waited for', () async {
    world.write('${world.root}/$kQueue/.new.4242', '');
    ticket(1, '999999 wait ? (cmake old) since $_old', isAlive: false);
    final ahead = [
      for (final number in [2, 3, 4])
        ticket(number, '1 held card-$number (cmake) since $_old'),
    ];
    var hasRun = false;
    final build = lock.held('b', 'make', output, () async => hasRun = true);
    await pause();
    expect(hasRun, isFalse);
    expect(said(), endsWith('; 3 ahead\n'));
    ahead.first.close();
    await build;
    expect(hasRun, isTrue);
    expect('waiting'.allMatches(said()), hasLength(1));
    expect([for (final file in tickets(world.root)) file], [path(3), path(4)]);
  });

  test('a build waits for memory, but not when it is the only one', () async {
    free(0);
    expect(await lock.held('a', 'make', output, () async => 1), 1);
    final other = ticket(1, '$pid wait b (make) since $_old');
    var hasRun = false;
    final build = lock.held('a', 'make', output, () async => hasRun = true);
    await pause();
    expect(hasRun, isFalse);
    free(6000);
    await build;
    expect(hasRun, isTrue);
    other.close();
  });

  test('a check of the board gets its place back after a restart', () async {
    ticket(1, '9 gone card (make) since $_old board', isAlive: false);
    await lock.held('card', 'make', output, () async {
      final own = Ticket.read(path(1));
      expect((own.state, own.pid, own.isBoard), ('held', pid, true));
    });
    ticket(1, '9 gone card (make) since $_old board', isAlive: false);
    File(path(1)).setLastModifiedSync(DateTime(2026));
    await lock.held('card', 'make', output, () async {});
    expect(tickets(world.root), isEmpty);
  });

  test('an old program that holds all slots still counts', () async {
    world.env['TODOIMPL_BUILD_SLOTS'] = '1';
    final old = Flock('${world.root}/build.lock', create: true)..tryLock();
    var hasRun = false;
    final build = lock.held('a', 'make', output, () async => hasRun = true);
    await pause();
    expect(hasRun, isFalse);
    expect(said(), contains('held by another build'));
    old.close();
    await build;
    expect(hasRun, isTrue);
  });

  test('light checks go one by one, below a held lock nothing waits', () async {
    final busy = Flock('${world.root}/light.lock', create: true)..tryLock();
    var hasRun = false;
    final check = lock.light('a', 'ruff', output, () async => hasRun = true);
    await pause();
    expect(hasRun, isFalse);
    expect(said(), contains('held by another check'));
    world.env[kHeldName] = '1';
    expect(await lock.light('b', 'ruff', output, () async => 1), 1);
    expect(await lock.held('b', 'make', output, () async => 1), 1);
    busy.close();
    await check;
  });

  test('what a build may still take', () {
    Ticket build(String state, String command, {bool isNew = false}) => Ticket(
      1,
      pid: pid,
      state: state,
      command: command,
      since: isNew ? stamp(DateTime.now()) : _old,
      isBoard: true,
    );
    expect([needs('make'), needs('fvm flutter test')], [3000, 5000]);
    expect(needs('flutter test a_test.dart'), 3000);
    expect(grows(build('wait', 'flutter test')), 8000);
    expect(grows(build('held', 'make', isNew: true)), 3000);
    expect(grows(build('held', 'make')), 0);
  });

  test('only known tools are light, only installs are free', () {
    const night = 'timeout -k 5 2700 bash -c';
    final lanes = {
      for (final command in [
        ...['ruff check . && ruff format .', 'FOO=1 shellcheck a.sh | head'],
        ...['uv run --frozen mypy server', "$night 'ruff check .'"],
        ...["bash -c 'cd app && ruff check .'", 'uv sync && ruff check .'],
        "$night 'bash scripts/check_repo_contract.sh'",
        'capped.sh python3 -m mypy --strict x.py > /tmp/o 2>&1',
      ])
        command: Lane.light,
      for (final command in [
        ...['make test', 'ruff check . ; pnpm build', "$night 'make test'"],
        ...['cd app && bash scripts/check_repo_contract.sh', 'bash', 'cd app'],
        ...['pnpm install left-pad', 'uv sync && make test', 'echo hi', ''],
        ...[r'ruff $(x)', 'ruff `ls`', '(ruff .)', 'ruff . &', 'ruff .\nmake'],
        ...['ruff "unclosed', 'pre-commit run', 'python3 x.py'],
      ])
        command: Lane.heavy,
      for (final command in [
        ...['uv sync --frozen --quiet', 'pnpm install --frozen-lockfile'],
        "$night 'cd app && fvm flutter pub get --enforce-lockfile'",
      ])
        command: Lane.free,
    };
    for (final MapEntry(key: command, value: lane) in lanes.entries) {
      expect(classify(command, world.top), lane, reason: command);
    }
  });

  test('pre-commit is light when no hook builds or tests', () {
    world
      ..write('${world.top}/scripts/lines.py', '# make sure\nprint(1)\n')
      ..write('${world.top}/scripts/app.sh', 'flutter test\n')
      ..write('${world.top}/scripts/big.py', 'x = 1\n' * 20000);
    for (final (entry, lane) in [
      ('python3 scripts/lines.py', Lane.light),
      ('scripts/none.sh', Lane.light),
      ('flutter analyze', Lane.heavy),
      ('bash scripts/app.sh', Lane.heavy),
      ('python3 scripts/big.py', Lane.heavy),
      ("python3 'unclosed", Lane.heavy),
      ('python3 scripts/lines.py --run-tests', Lane.heavy),
    ]) {
      world.write(
        '${world.top}/.pre-commit-config.yaml',
        'repos:\n  - hooks:\n      - id: lines\n        entry: $entry\n',
      );
      expect(classify('pre-commit run -a', world.top), lane, reason: entry);
    }
  });
}

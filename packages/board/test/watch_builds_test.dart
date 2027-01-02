import 'dart:convert';
import 'dart:io';

import 'package:board/src/files.dart';
import 'package:board/src/flock.dart';
import 'package:board/src/queue/ticket.dart';
import 'package:board/src/watch/heavy.dart';
import 'package:board/src/watch/pc.dart';
import 'package:board/src/watch/saved.dart';
import 'package:board/src/watch/watcher.dart';
import 'package:test/test.dart';

import 'fake_pc.dart';
import 'world.dart';

const int _pid = 4000000; // No such process.
const double _step = 2;

/// A PC with a build slot, and the watcher that looks at it.
class _Slot {
  new() : pc = FakePc.make() {
    pc
      ..time = DateTime(2027, 1, 15, 9).millisecondsSinceEpoch / 1000
      ..write('${pc.proc}/loadavg', '45.0 40 40 1/2 3\n');
    heavy = FakeHeavy(pc.env);
    restart();
  }

  final FakePc pc;
  late final FakeHeavy heavy;
  late Watcher watcher;
  final List<String> told = [];
  final List<String> warned = [];
  Flock? _ticket;

  void restart({double quiet = 120}) => watcher = Watcher(
    pc,
    pc.root,
    heavy: heavy,
    tell: (card, text) => told.add('$card: $text'),
    warn: warned.add,
    quiet: quiet,
  );

  /// Gives a build the slot. Its wrapper has one tool.
  void hold(int number, String command, {String card = 'c1-0'}) {
    final wrapper = _pid + 10 * number;
    final since = DateTime.fromMillisecondsSinceEpoch((pc.time * 1000).round());
    final name = '$number'.padLeft(12, '0');
    final path = '${pc.root}/$kQueue/$name';
    pc
      ..start(wrapper, 1, 'bash /x/buildlock.sh', group: '$kSlice/a.scope')
      ..start(wrapper + 1, wrapper, command, group: '$kSlice/a.scope')
      ..tell('$kSlice/a.scope', 'cpu.max', '1600000 100000\n')
      ..write('${pc.proc}/$wrapper/task/$wrapper/children', '${wrapper + 1} ')
      ..write(path, '$wrapper held $card ($command) since ${stamp(since)}\n');
    _ticket = Flock(path)..tryLock();
    addTearDown(_ticket!.close);
  }

  void free() => _ticket!.close();

  /// Runs a build of one thread that gets [share] of a CPU for [wall] s. The
  /// board restarts after [restart] s, and looks again 10 s later.
  Future<void> build(
    int number,
    String command,
    double wall,
    double share, {
    double? restart,
    bool isBlind = false,
  }) async {
    hold(number, command);
    final tool = _pid + 10 * number + 1;
    final start = pc.time;
    while (pc.time < start + wall) {
      pc.time += _step;
      final passed = pc.time - start;
      pc
        ..uses(tool, (passed * share * 100).round(), tool - 1)
        ..tell(
          '$kSlice/a.scope',
          'cpu.stat',
          'nr_periods ${(pc.time * 10).round()}\n'
              'nr_throttled ${(pc.time * 8).round()}\n',
        );
      if (!isBlind) {
        final ran = (passed * share * 1e9).round();
        final stood = (passed * (1 - share) * 1e9).round();
        final task = '${pc.proc}/$tool/task/$tool';
        pc.write('$task/schedstat', '$ran $stood 1\n');
      }
      if (restart != null && passed > restart && passed < restart + 10) {
        this.restart();
        continue;
      }
      await watcher.measure();
    }
    free();
    await watcher.measure();
  }

  List<Map<String, Object?>> get errors =>
      switch (readJson('${pc.top}/state/app-errors/heavy-builds.json')) {
        {'version': 1, 'errors': final List<Object?> all} => all.cast(),
        _ => const [],
      };

  List<Map<String, Object?>> get lines {
    final file = File('${pc.root}/heavy-builds.jsonl');
    return file.existsSync()
        ? file.readAsLinesSync().map(jsonDecode).toList().cast()
        : const [];
  }
}

Matcher _has(Map<String, Object?> fields) => predicate<Map<String, Object?>>(
  (one) => fields.entries.every((field) => one[field.key] == field.value),
  'has $fields',
);

void main() {
  late _Slot slot;
  setUp(() => slot = _Slot());

  group('a build over 60 s', () {
    test('that other work slowed counts in one record of the board', () async {
      await slot.build(1, 'flutter build apk', 100, 0.4);
      slot.heavy.repo = 'kuhyx/other';
      await slot.build(2, 'cargo test', 80, 0.3);
      expect(slot.errors, [
        _has({
          'app': 'todoimplementer',
          'repo': 'kuhyx/todoImplementer',
          'signature': 'pc-overloaded',
          'kind': 'pc.overload',
          'count': 2,
          'open': true,
          'detail':
              'last: kuhyx/other, card c1-0, 80 s (about 24 s without other '
              "work, 24 s CPU, 56 s of its threads' time waiting for a CPU, "
              'CPU limit hit in 80% of the time, load 45): cargo test',
        }),
      ]);
      expect(slot.lines, [
        _has({
          'repo': 'kuhyx/demo',
          'verdict': 'overload',
          'cpu_s': 40.0,
          'waited_s': 60.0,
          'load': 45.0,
          'throttled': 0.8,
        }),
        _has({'repo': 'kuhyx/other'}),
      ]);
    });

    test('that is slow itself is a ticket of its repo', () async {
      await slot.build(1, 'flutter build apk', 100, 0.9);
      final error = slot.errors.single;
      expect(
        error,
        _has({
          'app': 'demo',
          'kind': 'perf.heavybuild',
          'signature': 'heavy-flutter-build',
          'count': 1,
        }),
      );
      expect(
        error['detail'],
        contains(
          'about 61 s without other work, 61 s CPU, '
          "7 s of its threads' time waiting for a CPU",
        ),
      );
      expect(slot.lines.single, _has({'verdict': 'slow', 'alone_s': 90.0}));
    });

    test('that lost nothing to other work is no overload', () async {
      await slot.build(1, 'dart test -r json', 60, 0.995);
      expect(slot.errors.single, _has({'app': 'demo', 'count': 1}));
      expect(slot.lines.single, _has({'verdict': 'slow'}));
    });

    test('that nobody could measure is a ticket of its repo', () async {
      await slot.build(1, 'flutter build apk', 70, 0.2, isBlind: true);
      final error = slot.errors.single;
      expect(error, _has({'app': 'demo', 'kind': 'perf.heavybuild'}));
      expect(error['detail'], contains('60 s not measured'));
      expect(slot.lines.single, _has({'verdict': 'slow', 'unknown_s': 70.0}));
    });

    test('of no known card is in no report', () async {
      slot.heavy.repo = null;
      await slot.build(1, 'cargo build', 70, 1);
      expect(slot.errors, isEmpty);
    });

    test('has to be over it', () async {
      await slot.build(1, 'flutter build apk', 50, 0.1);
      expect([...slot.errors, ...slot.lines], isEmpty);
    });
  });

  group('after a restart', () {
    test('a build that other work slowed is still no fault', () async {
      await slot.build(1, 'flutter build apk', 80, 0.5, restart: 50);
      expect(slot.errors.single, _has({'signature': 'pc-overloaded'}));
      expect(
        slot.lines.single,
        _has({
          'verdict': 'overload',
          'wall_s': 80.0,
          'alone_s': 40.0,
          'unknown_s': 0.0,
        }),
      );
    });

    test('a slow one has still one ticket', () async {
      await slot.build(1, 'flutter build apk', 120, 0.9, restart: 90);
      expect(slot.errors.single, _has({'app': 'demo', 'count': 1}));
      expect(slot.lines.single, _has({'verdict': 'slow', 'wall_s': 120.0}));
    });

    test('one that ended meanwhile counts up to there', () async {
      await slot.build(1, 'flutter build apk', 70, 0.9, restart: 68);
      expect(slot.lines.single, _has({'verdict': 'slow', 'wall_s': 68.0}));
      slot.restart();
      await slot.build(1, 'flutter build apk', 40, 0.9); // The same number.
      expect(slot.lines, hasLength(1));
    });

    test('a file that does not read is no build', () {
      for (final text in [
        ...['', '{}'],
        '[{"ticket": {}}, 3, {"ticket": {"seq": 1}, "meter": {}, "more": {}}]',
      ]) {
        slot.pc.write('${slot.pc.root}/held-meters.json', text);
        expect(loadHeld(slot.pc.root), isEmpty);
      }
    });
  });

  group('a build that does nothing', () {
    /// Ticks each 10 s until [end]; gives the time of the first signal.
    Future<double?> cut([
      double end = 300,
      void Function(int step)? work,
    ]) async {
      final start = slot.pc.time;
      for (var step = 0; slot.pc.time < start + end; step++) {
        work?.call(step);
        await slot.watcher.tick();
        if (slot.pc.signals.isNotEmpty) return slot.pc.time - start;
        slot.pc.time += 10;
      }
      return null;
    }

    test('loses its slot after two minutes, and its card hears it', () async {
      slot.hold(1, 'cmake A');
      expect(await cut(), 120);
      expect(slot.pc.signals, [(_pid + 10, ProcessSignal.sigusr1)]);
      expect(slot.told, ['c1-0: reclaimed: cmake A, 120 s']);
      expect(slot.warned.single, contains('ticket 1, pid ${_pid + 10}'));
    });

    test('has the name of its run folder without a card', () async {
      slot
        ..hold(1, 'cmake A', card: '?')
        ..restart(quiet: 0.6);
      final cwd = Link('${slot.pc.proc}/${_pid + 10}/cwd')
        ..createSync('${slot.pc.root}/c2-0/wt');
      await cut();
      expect(slot.told, ['c2-0: reclaimed: cmake A, 0.6 s']);
      cwd.updateSync('/elsewhere');
      slot.pc.signals.clear();
      await cut();
      expect(slot.told, hasLength(1));
      expect(slot.warned, hasLength(2));
    });

    test('keeps its slot while it reads, computes or starts one', () async {
      slot.hold(1, 'cargo A');
      const tool = _pid + 11;
      void moves(int step, int bytes) => slot.pc.write(
        '${slot.pc.proc}/$tool/io',
        'rchar: ${step * bytes}\nwchar: 0\n',
      );
      expect(await cut(300, (step) => moves(step, 2000)), isNull);
      expect(
        await cut(300, (step) => slot.pc.uses(tool, step * 50, tool - 1)),
        isNull,
      );
      final children = '${slot.pc.proc}/$tool/task/$tool/children';
      expect(
        await cut(300, (step) => slot.pc.write(children, '${70 + step} ')),
        isNull,
      );
      // It waits for the disk.
      slot.pc.uses(tool, 0, tool - 1, state: 'D');
      expect(await cut(), isNull);
      // A hung one moves a few bytes each two minutes.
      slot.pc.uses(tool, 0, tool - 1);
      expect(await cut(300, (step) => moves(step, 56)), isNotNull);
    });

    test('keeps it when it is of the board or of another program', () async {
      slot.hold(1, 'cmake A');
      slot.pc.write('${slot.pc.proc}/${_pid + 10}/cmdline', 'python3\x00');
      expect(await cut(), isNull);
      expect(slot.told, isEmpty);
    });
  });

  test('once a minute it stops the browsers of tests that died', () async {
    const mine = '--user-data-dir=/tmp/flutter_tools_chrome_device.X';
    slot.pc
      ..start(2, 1, 'systemd', group: 'init.scope')
      ..start(30, 2, 'chromium --headless $mine', group: '$kTerminals/a.scope');
    await slot.watcher.tick();
    await slot.watcher.tick();
    expect(slot.pc.signals, [(30, ProcessSignal.sigkill)]);
  });

  test('the record of a command is named by its tool and its step', () {
    for (final (command, name) in [
      ('godot --headless --path /x/wt --import', 'heavy-godot-import'),
      ('flutter test --coverage', 'heavy-flutter-test'),
      ('uv run --frozen pytest -n 4', 'heavy-uv-pytest'),
      ('pnpm --dir web run build', 'heavy-pnpm-build'),
      ('pre-commit run --all-files', 'heavy-pre-commit-run'),
      ('/usr/bin/cargo', 'heavy-cargo'),
    ]) {
      expect(signatureOf(command), name);
    }
  });

  test('a build has the repo of its checkout, else of its card', () async {
    final world = World();
    addTearDown(world.delete);
    final heavy = HeavyBuilds(world.env);
    final clone = world.repo(commands: {});
    final tree = '${world.top}/tree';
    world
      ..git(clone, ['worktree', 'add', '-q', '--detach', tree])
      ..write('${world.root}/c1-0/state.json', '{"repo": "kuhyx/demo"}')
      ..write(
        '${world.root}/p2-0/children/p2-3/state.json',
        '{"repo": "Owner/Game_X"}',
      );
    // Else git names the folder that stands for GitHub.
    final bare = '${world.top}/remotes/demo.git';
    world.git(clone, ['config', '--remove-section', 'url.$bare']);
    expect(await heavy.repoIn(tree), 'kuhyx/demo');
    world.git(clone, ['remote', 'set-url', 'origin', 'https://x.org/a/b']);
    expect(await heavy.repoIn(clone), isNull);
    world.git(clone, ['remote', 'remove', 'origin']);
    expect(await heavy.repoIn(tree), 'kuhyx/demo'); // The name of its clone.
    world.git(world.top, ['init', '-q', 'scratch']);
    expect(await heavy.repoIn('${world.top}/scratch'), isNull);
    expect(await heavy.repoIn(world.top), isNull);
    expect(['c1-0', 'p2-3', 'zz-0', '?'].map(heavy.repoOf), [
      'kuhyx/demo',
      'Owner/Game_X',
      null,
      null,
    ]);
  });

  test('the program looks when no other does, until its stdin ends', () async {
    final pc = slot.pc..works(0);
    final said = File('${pc.root}/build.most');
    final other = Flock('${pc.root}/watch-builds.lock', create: true)
      ..tryLock();
    final process = await Process.start(
      Platform.resolvedExecutable,
      ['bin/watch_builds.dart'],
      environment: {...pc.env, 'TODOIMPL_PC': pc.top},
    );
    addTearDown(() => process.kill(ProcessSignal.sigkill));
    final errors = process.stderr.transform(utf8.decoder).join();
    await Future<void>.delayed(const Duration(seconds: 2));
    expect(said.existsSync(), isFalse);
    other.close();
    for (var n = 0; n < 200 && !said.existsSync(); n++) {
      await Future<void>.delayed(const Duration(milliseconds: 50));
    }
    expect(said.readAsStringSync(), endsWith(' 3\n'));
    await process.stdin.close();
    expect(await process.exitCode.timeout(const Duration(seconds: 5)), 0);
    expect(await errors, isEmpty);
  });
}

import 'dart:io';

import 'package:board/src/nolimit/deskless.dart';
import 'package:board/src/nolimit/lent_libraries.dart';
import 'package:board/src/nolimit/steps.dart';
import 'package:board/src/nolimit/tickets.dart';
import 'package:test/test.dart';

import 'world.dart';

const String _cap = "echo 'TIME CAP: this capped.sh job was killed at 60s.'";

void main() {
  late World world;
  late StepRunner steps;
  Future<Step> run(String command, {int limit = 60}) =>
      steps.run('gate', command, world.top, Duration(seconds: limit));

  void build(Map<String, String> more, {Desktop Function()? desktop}) {
    final env = world.env..addAll(more);
    steps = StepRunner(
      env,
      lent: LentLibraries(env, browser: '${world.top}/none'),
      desktop: desktop?.call(),
    );
  }

  setUp(() {
    world = World();
    build({});
  });
  tearDown(() => world.delete());

  test('a step past the limit is cut', () async {
    final cut = await run('echo started; sleep 30', limit: 1);
    expect(cut.code, isNull);
    expect((cut.isPassed, cut.isCapped), (false, false));
    expect(cut.seconds, lessThan(10));
    expect(cut.tail, contains('started'));
  });

  test('a step keeps its exit code and its last lines', () async {
    final ok = await run('seq 1 100');
    expect(ok.isPassed, isTrue);
    expect(ok.tail, startsWith('21\n'));
    final red = await run('echo boom >&2; exit 3');
    expect((red.code, red.tail), (3, 'boom'));
    expect((await run('exit 124')).code, 124);
    expect((await run('exit 75')).isStopped, isTrue);
    expect((await run(r'kill -TERM $$')).isPassed, isFalse);
  });

  test('a failure above the last lines is kept', () async {
    final red = await run(
      "seq 1 9; echo 'ERROR tests/a.py::t1 - Failed: x'; "
      "echo 'make: *** [Makefile:9: test] Error 1'; seq 1 90; "
      "echo 'FAILED tests/b.py::t2 - y'; exit 2",
    );
    expect(red.named.split('\n'), [
      'ERROR tests/a.py::t1 - Failed: x',
      'make: *** [Makefile:9: test] Error 1',
    ]);
    expect(red.tail, endsWith('\nFAILED tests/b.py::t2 - y'));
    expect(failuresOf(red), ['tests/b.py::t2', 'tests/a.py::t1']);
    final many = await run("seq -f 'FAILED t.py::t%g' 1 200; exit 1");
    expect(many.named.split('\n'), hasLength(40));
  });

  test('only test files of vitest count as failures', () {
    const said = ' FAIL  src/a.test.ts > b\nFAIL Required test coverage\n';
    expect(failuresOf(const Step('a', 'b', 1, tail: said)), ['src/a.test.ts']);
    const log = 'ERROR: Coverage 3\nERROR x\nERROR a.py';
    expect(failuresOf(const Step('a', 'b', 1, tail: log)), ['a.py']);
  });

  test('the limit of a session is a cut, not a red step', () async {
    final cut = await run('$_cap; seq 1 5; exit 143');
    expect((cut.code, cut.isCapped), (null, true));
    expect((await run('$_cap; exit 0')).isPassed, isTrue);
    // The output of a test, not the last words.
    final red = await run('$_cap; seq 1 20; exit 1');
    expect((red.code, red.isCapped), (1, false));
  });

  test('a step has the limits, the pool and the tools of its own', () async {
    Directory('${world.top}/osm-planner').createSync();
    build({
      'PATH': '/first:/usr/bin/:${world.top}/venv/bin',
      'VIRTUAL_ENV': '${world.top}/venv',
    });
    final names = await steps.namesFor('${world.top}/osm-planner');
    final home = world.env['HOME'];
    expect(names, {
      'CLAUDE_CODE_SESSION_ID': 'todoimplosmplanner',
      'CAP_MEM': '4G',
      'CAP_CPU_PCT': '50',
      'PATH': '/first:/usr/bin/:$home/.local/bin:/usr/local/bin',
    });
    build({'CLAUDE_CODE_SESSION_ID': 'abc', 'PATH': '/usr/bin'});
    expect(
      (await run(r'echo $CLAUDE_CODE_SESSION_ID $CAP_MEM $TMPDIR')).tail,
      'abc 4G ${world.top}/temp',
    );
  });

  group('the desktop', () {
    late ServerSocket server;
    setUp(() async {
      final address = InternetAddress('${world.top}/X7', type: .unix);
      server = await ServerSocket.bind(address, 0);
      build(
        {'DISPLAY': ':7'},
        desktop: () => Desktop(
          world.env,
          sockets: world.top,
          limit: const Duration(milliseconds: 300),
        ),
      );
    });
    tearDown(() => server.close());

    test('a step gets no display that hangs', () async {
      server.listen((_) {});
      for (var i = 0; i < 2; i++) {
        final said = await run(r'echo "[$DISPLAY]"; command -v Xvfb');
        expect(said.tail, '[]\n${world.root}/xvfb-no-glx/Xvfb');
      }
      expect(
        File('${world.root}/xvfb-no-glx/Xvfb').readAsStringSync(),
        '#!/bin/sh\nexec /usr/bin/Xvfb "\$@" -extension GLX\n',
      );
    });

    test('a display that answers stays, also one that says no', () async {
      server.listen((client) async {
        await client.first;
        client.destroy();
      });
      expect((await run(r'echo "[$DISPLAY]"')).tail, '[:7]');
    });

    test('a display without a server here does not hang', () async {
      final desktop = Desktop(world.env, sockets: world.top);
      for (final display in ['', ':8', 'far:0']) {
        expect(await desktop.hangs(display), isFalse, reason: display);
      }
    });
  });

  group('a library that the browser misses', () {
    late LentLibraries lent;
    void package(String name, String library, int age) {
      final tree = '${world.top}/tree-$name';
      world.write('$tree/usr/lib/$library.0.0', 'code of $name');
      Link('$tree/usr/lib/$library').createSync('$library.0.0');
      final file = '${world.top}/pkg/$name-x86_64.pkg.tar.gz';
      world
        ..write('$file.sig', 'signature')
        ..run(world.top, ['tar', '-czf', file, '-C', tree, 'usr']);
      File(file).setLastModifiedSync(DateTime.utc(2026, 1, age));
    }

    setUp(() {
      world
        ..write('${world.top}/chromium', 'x')
        ..script(
          'bin/ldd',
          r"printf '\tlibc.so.6 => /usr/lib/libc.so.6 (0x1)\n'"
              '\n'
              r"printf '\tlibutf.so.37 => not found\n'",
        );
      lent = LentLibraries(
        world.env,
        browser: '${world.top}/chromium',
        packages: '${world.top}/pkg',
      );
    });

    test('comes from the newest old package that has it', () async {
      package('utf-9.3.0-1', 'libutf.so.37', 1);
      package('utf-9.3.3-1', 'libutf.so.37', 2);
      package('utf-9.5.0-1', 'libutf.so.38', 3);
      final folder = '${world.root}/lent-libs';
      expect(await lent.names(), {'LD_LIBRARY_PATH': folder});
      expect(File('$folder/libutf.so.37').readAsStringSync(), endsWith('.3-1'));
      expect(Directory(folder).listSync(), hasLength(1));
      Directory('${world.top}/pkg').deleteSync(recursive: true);
      world.env['LD_LIBRARY_PATH'] = '/mine';
      expect(await lent.names(), {'LD_LIBRARY_PATH': '$folder:/mine'});
    });

    test('stays away when no package has it, and when none misses', () async {
      package('utf-9.5.0-1', 'libutf.so.38', 3);
      expect(await lent.names(), isEmpty);
      world.script('bin/ldd', 'echo "libc.so.6 => /usr/lib/libc.so.6"');
      expect(await lent.names(), isEmpty);
    });
  });
}

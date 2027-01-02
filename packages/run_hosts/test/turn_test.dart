import 'dart:convert';
import 'dart:io';

import 'package:run_hosts/src/proc.dart';
import 'package:run_hosts/src/turn.dart';
import 'package:test/test.dart';

void main() {
  late String run;
  late String locks;

  setUp(() {
    final made = Directory.systemTemp.createTempSync('turn');
    addTearDown(() => made.deleteSync(recursive: true));
    run = '${made.path}/abcd1234-0';
    locks = '${made.path}/locks';
    Directory(run).createSync();
    Directory('$locks/build.queue').createSync(recursive: true);
  });

  String text(String name) => File('$run/$name').readAsStringSync();
  Map<String, Object?> json(String name) =>
      jsonDecode(text(name)) as Map<String, Object?>;

  void invocation(List<String> command, {double? limit, String? folder}) {
    File('$run/s-1.invoke.json').writeAsStringSync(
      jsonEncode({
        'argv': command,
        'cwd': folder ?? run,
        'env': {...Platform.environment, 'ŻÓŁW': 'a b'},
        'timeout': limit,
        'lock': '$locks/build.lock',
      }),
    );
    File('$run/turn.pid').writeAsStringSync(
      jsonEncode({'stem': 's-1', 'unit': 'u', 'launched': 1.5}),
    );
  }

  Future<Map<String, Object?>> turn(
    String command, {
    double? limit,
    String? folder,
  }) async {
    invocation(['bash', '-c', command], limit: limit, folder: folder);
    await hostTurn(run, 's-1', look: const Duration(milliseconds: 100));
    expect(File('$run/s-1.invoke.json').existsSync(), false);
    return json('s-1.exit.json');
  }

  test('a turn ends as its command does and names its processes', () async {
    const command = r'echo $$; pwd; echo $ŻÓŁW >&2; wc -c; exit 3';
    final done = await turn(command.replaceAll(r'$ŻÓŁW', '"a b"'), limit: 30);
    final id = done['pid'];
    expect((done['code'], done.length), (3, 3));
    expect(text('s-1.stream.jsonl'), '$id\n$run\n0\n');
    expect(text('s-1.stderr.log'), 'a b\n');
    final record = json('turn.pid');
    expect(
      (record['stem'], record['unit'], record['launched'], record['pid']),
      ('s-1', 'u', 1.5, id),
    );
    expect(record['start'], matches(r'^\d+$'));
    expect((record['host_pid'], record['host_start']), (pid, startOf(pid)));
    expect((await turn(r'kill -9 $$'))['code'], -9);
  });

  test('a turn past its limit stops', () async {
    final done = await turn('sleep 77', limit: 0.3);
    expect((done['code'], done['timeout']), (-15, true));
    expect(
      text('s-1.stderr.log'),
      'turn exceeded its 0.3 s limit, 0 s on the build lock not counted: '
      'stopped by the host\n',
    );
  });

  test('the clock stands still while the turn waits for a build', () async {
    final lock = File('$locks/build.lock.1')..createSync();
    final ready = '$locks/ready';
    final holder = await Process.start('flock', [
      ...[lock.path, 'sh', '-c', 'touch $ready; sleep 1.5'],
    ]);
    addTearDown(holder.kill);
    while (!File(ready).existsSync()) {
      await Future<void>.delayed(const Duration(milliseconds: 20));
    }
    final done = await turn(
      '(flock ${lock.path} true; exit 4); exit \$?',
      limit: 0.7,
    );
    expect((done['code'], done['timeout']), (4, null));
  });

  test('a ticket of the queue stops the clock, one of another card does not, '
      'nor does a turn that talks', () async {
    final ticket = '$locks/build.queue/0007';
    String wait(String who) =>
        '(echo "$who wait ? (dart test) since now" > $ticket; '
        'sleep 1.2; true); '
        r'exit $?';
    expect((await turn(wait(r'$BASHPID'), limit: 0.6))['code'], 0);
    final other = await Process.start('sleep', ['30'], workingDirectory: '/');
    addTearDown(other.kill);
    expect((await turn(wait('${other.pid}'), limit: 0.6))['timeout'], true);
    final talk = wait(r'$BASHPID').replaceFirst(
      'sleep 1.2',
      'for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do '
          'echo; sleep 0.08; done',
    );
    expect((await turn(talk, limit: 0.6))['timeout'], true);
  });

  test('a turn that the server gave up does not start', () async {
    invocation(['touch', '$run/started']);
    File('$run/turn.pid').writeAsStringSync('{"stem": "s-2"}');
    await hostTurn(run, 's-1');
    expect(json('s-1.exit.json')['code'], 125);
    expect(json('turn.pid'), {'stem': 's-2'});
    invocation(['touch', '$run/started']);
    File('$run/turn.pid').deleteSync();
    await hostTurn(run, 's-1');
    expect(json('s-1.exit.json')['code'], 125);
    expect(File('$run/started').existsSync(), false);
  });

  test('a stop of the host still writes the record', () async {
    invocation(['bash', '-c', 'trap "exit 5" TERM; echo up; sleep 60 & wait']);
    final host = await Process.start(Platform.resolvedExecutable, [
      ...['bin/turn_host.dart', run, 's-1'],
    ]);
    final out = File('$run/s-1.stream.jsonl');
    while (!out.existsSync() || out.lengthSync() == 0) {
      await Future<void>.delayed(const Duration(milliseconds: 20));
    }
    host.kill();
    expect(await host.exitCode, 0);
    expect(json('s-1.exit.json')['code'], 5);
  });

  test('a turn that cannot start says so', () async {
    await hostTurn(run, 's-1');
    expect(json('s-1.exit.json')['code'], 126);
    final done = await turn('true', folder: '$run/none');
    expect((done['code'], done['pid']), (127, null));
    expect(done['error'], isNotNull);
    invocation(['$run/no-claude']);
    await hostTurn(run, 's-1');
    expect(json('s-1.exit.json')['code'], 127);
    expect(text('s-1.stderr.log'), contains('no-claude'));
  });
}

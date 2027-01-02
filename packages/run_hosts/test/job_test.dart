import 'dart:convert';
import 'dart:io';

import 'package:run_hosts/src/job.dart';
import 'package:test/test.dart';

void main() {
  late String run;

  setUp(() {
    final made = Directory.systemTemp.createTempSync('job');
    addTearDown(() => made.deleteSync(recursive: true));
    run = made.path;
    Directory('$run/jobs').createSync();
  });

  Map<String, Object?> record() =>
      jsonDecode(File('$run/jobs/a.exit.json').readAsStringSync())
          as Map<String, Object?>;

  File invocation(
    String command, {
    double? limit,
    double? idle,
    String? folder,
  }) => File('$run/jobs/a.invoke.json')
    ..writeAsStringSync(
      jsonEncode({
        'command': command,
        'cwd': folder ?? run,
        'env': {...Platform.environment, 'ŻÓŁW': 'a b'},
        'limit': limit,
        'idle': idle,
      }),
    );

  Future<(Object?, Object?)> job(
    String command, {
    double? limit,
    double? idle,
    String? folder,
  }) async {
    final invoke = invocation(
      command,
      limit: limit,
      idle: idle,
      folder: folder,
    );
    await hostJob(
      run,
      'a',
      look: const Duration(milliseconds: 100),
      unit: false,
    );
    expect(invoke.existsSync(), false);
    return (record()['code'], record()['error']);
  }

  String output() => File('$run/jobs/a.out').readAsStringSync();

  test('the job ends as its command does', () async {
    const command = 'pwd; printenv ŻÓŁW >&2; wc -c; exit 3';
    expect(await job(command, limit: 30), (3, null));
    expect(output(), '$run\na b\n0\n');
    expect(await job(r'kill -9 $$'), (137, null));
  });

  test('a job past its limit stops with all that it started', () async {
    const command = r'sleep 77 & echo $!; wait';
    final (code, error) = await job(command, limit: 0.5);
    expect(code, 124);
    expect(error, 'the job ran over 0.5 s and was stopped');
    final left = Directory('/proc/${output().trim()}');
    for (var i = 0; i < 20 && left.existsSync(); i++) {
      await Future<void>.delayed(const Duration(milliseconds: 50));
    }
    expect(left.existsSync(), false);
  });

  test('a job that only waits is stopped', () async {
    final (code, error) = await job('while :; do sleep 0.2; done', idle: 0.6);
    expect(code, 124);
    expect(
      error,
      startsWith('the job only waited (bash, sleep) and wrote no '),
    );
    expect(error, contains('output for 0.6 s, so'));
  });

  test('output or work keeps a job alive', () async {
    const talk = r'for i in $(seq 1 12); do echo $i; sleep 0.1; done';
    expect(await job(talk, idle: 0.5), (0, null));
    expect(await job("python3 -c 'import time; time.sleep(1)'", idle: 0.4), (
      0,
      null,
    ));
  });

  test('a stop of the host still writes the record', () async {
    invocation('trap "exit 5" TERM; echo up; sleep 60 & wait');
    final host = await Process.start(Platform.resolvedExecutable, [
      ...['bin/run_host.dart', 'jobhost', run, 'a'],
    ]);
    final out = File('$run/jobs/a.out');
    while (!out.existsSync() || out.lengthSync() == 0) {
      await Future<void>.delayed(const Duration(milliseconds: 20));
    }
    host.kill();
    expect(await host.exitCode, 0);
    expect(record()['code'], 5);
  });

  test('a job that cannot start says so', () async {
    await hostJob(run, 'a');
    expect(record()['code'], 126);
    final (code, error) = await job('true', folder: '$run/none');
    expect(code, 127);
    expect(error, isNotNull);
  });
}

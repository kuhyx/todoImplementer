/// Holds one job of a card. Python: `runner/jobhost.py`.
library;

import 'dart:async';
import 'dart:io';

import 'package:python_compat/python_compat.dart';
import 'package:run_hosts/src/child.dart';
import 'package:run_hosts/src/idle.dart';
import 'package:run_hosts/src/store.dart';

const int _over = 124;
const int _badInvocation = 126;
const int _notStarted = 127;

typedef _Invocation = ({
  String command,
  String folder,
  Map<String, String> environment,
  double? limit,
  double? idle,
});

/// Reads the file of the job and deletes it: it may hold secrets.
_Invocation? _take(File file) {
  try {
    final data = pythonJsonDecode(file.readAsStringSync());
    file.deleteSync();
    if (data case {
      'command': final String command,
      'cwd': final String folder,
      'env': final Map<String, Object?> environment,
    }) {
      double? seconds(String name) => switch (data[name]) {
        final num value when value != 0 => value.toDouble(),
        _ => null,
      };
      return (
        command: command,
        folder: folder,
        environment: environment.cast(),
        limit: seconds('limit'),
        idle: seconds('idle'),
      );
    }
  } on FileSystemException {
    return null;
  } on FormatException {
    return null;
  }
  return null;
}

Duration _seconds(double count) =>
    Duration(microseconds: (count * Duration.microsecondsPerSecond).round());

/// Runs the job [id] of [run] to its end and writes down how it ended.
///
/// SIGTERM stops the job, and the record comes all the same. [look] is the time
/// between two looks at whether it only waits; [unit] false leaves the unit
/// around this host out of them.
Future<void> hostJob(
  String run,
  String id, {
  Duration look = const Duration(seconds: 5),
  bool unit = true,
}) async {
  void finish(int code, [String? error]) => writeJson(
    '$run/jobs/$id.exit.json',
    {'code': code, 'ended': secondsOf(DateTime.now()), 'error': ?error},
  );

  Child? child;
  var asked = false;
  final signals = [
    for (final signal in [ProcessSignal.sigterm, ProcessSignal.sigint])
      signal.watch().listen((_) {
        asked = true;
        child?.stop();
      }),
  ];
  final timers = <Timer>[];
  try {
    final job = _take(File('$run/jobs/$id.invoke.json'));
    if (job == null) {
      const why = 'the invocation file is missing or unreadable';
      return finish(_badInvocation, why);
    }
    final output = '$run/jobs/$id.out';
    final Child started;
    try {
      started = child = await Child.start(
        ['/usr/bin/bash', '-lc', job.command],
        folder: job.folder,
        environment: job.environment,
        output: output,
      );
    } on ProcessException catch (error) {
      return finish(_notStarted, '$error');
    }
    if (asked) started.stop();
    String? over;
    void end(String why) {
      if (asked || over != null) return;
      over = why;
      started.stop();
    }

    if (job.limit case final limit?) {
      final said = pythonGeneral(limit);
      timers.add(
        Timer(
          _seconds(limit),
          () => end('the job ran over $said s and was stopped'),
        ),
      );
    }
    if (job.idle case final limit?) {
      final idle = Idle(output, limit, () => jobNames(started.id, unit: unit));
      timers.add(
        Timer.periodic(look, (_) {
          if (over != null || !idle.isOver) return;
          end(
            'the job only waited (${idle.waitedWith}) and wrote no output for '
            '${pythonGeneral(limit)} s, so what it waits for has most likely '
            'ended or failed: check it, and run the work itself in the job, '
            'not a wait for it',
          );
        }),
      );
    }
    final code = await started.code;
    finish(over == null ? code : _over, over);
  } finally {
    for (final timer in timers) {
      timer.cancel();
    }
    for (final signal in signals) {
      await signal.cancel();
    }
  }
}

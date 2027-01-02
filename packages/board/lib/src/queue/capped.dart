/// Runs a command of a repo below the limits of `capped.sh`. Python:
/// `runner/checks.py`.
library;

import 'dart:async';
import 'dart:io';

import 'package:board/src/git.dart';
import 'package:board/src/places.dart';
import 'package:board/src/queue/build_lock.dart';
import 'package:board/src/queue/lanes.dart';

const Duration _grace = Duration(seconds: 1);

// The output goes straight to the file: nobody has to read it.
const String _toFile =
    r'exec >>"$1" 2>&1 </dev/null || exit 127; shift; exec "$@"';

/// The name that gives the steps of [folder] a memory pool of their own.
Map<String, String> poolOf(String folder) {
  final name = nameOf(folder).replaceAll(RegExp('[^A-Za-z0-9]'), '');
  return {'CLAUDE_CODE_SESSION_ID': 'todoimpl$name'};
}

/// Runs [command] in [folder] once it has its place among the builds or the
/// linters; the output goes to the file [output]. Null when it ran longer than
/// [limit], without the wait: then the whole group ends.
///
/// [own] goes on top of [env].
Future<int?> runCapped(
  String command, {
  required String folder,
  required Duration limit,
  required String output,
  required Map<String, String> env,
  Map<String, String> own = const {},
}) {
  Future<int?> run() => _run(
    [
      switch (env['TODOIMPL_CAPPED']) {
        null || '' => '${env['HOME']}/.claude/scripts/capped.sh',
        final given => given,
      },
      ...['bash', '-c', command],
    ],
    folder,
    limit,
    output,
    {...outsideVenv(env), ...own, kHeldName: '1'},
  );
  final lock = BuildLock(env);
  return switch (classify(command, folder)) {
    .heavy => lock.held('board', command, output, run),
    .light => lock.light('board', command, output, run),
    .free => run(),
  };
}

Future<int?> _run(
  List<String> command,
  String folder,
  Duration limit,
  String output,
  Map<String, String> env,
) async {
  final process = await Process.start(
    '/usr/bin/setsid',
    ['/bin/sh', '-c', _toFile, 'sh', output, ...command],
    workingDirectory: folder,
    environment: env,
    includeParentEnvironment: false,
  );
  unawaited(process.stdout.drain<void>());
  unawaited(process.stderr.drain<void>());
  Future<int?> end(Duration limit) => process.exitCode
      .then<int?>((code) => code)
      .timeout(limit, onTimeout: () => null);
  final code = await end(limit);
  if (code != null) return code;
  Process.killPid(-process.pid);
  await end(_grace);
  Process.killPid(-process.pid, ProcessSignal.sigkill);
  await process.exitCode;
  return null;
}

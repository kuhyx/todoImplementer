/// Runs a program and keeps what it says.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

/// How a program ended.
class Done {
  /// It ended with [code] after it wrote [out] and [err].
  const new(this.code, {this.out = '', this.err = ''});

  /// The exit code; -N after the signal N.
  final int code;

  /// What it wrote to stdout.
  final String out;

  /// What it wrote to stderr.
  final String err;
}

/// Runs [command] with [env] alone; null when it took longer than [limit].
///
/// Throws a [ProcessException] when it cannot start.
Future<Done?> capture(
  List<String> command, {
  required Map<String, String> env,
  required Duration limit,
  String? folder,
}) async {
  final process = await Process.start(
    command.first,
    command.sublist(1),
    workingDirectory: folder,
    environment: env,
    includeParentEnvironment: false,
  );
  const codec = Utf8Codec(allowMalformed: true);
  final said = Future.wait([
    codec.decodeStream(process.stdout),
    codec.decodeStream(process.stderr),
  ]);
  unawaited(process.stdin.close().catchError((_) {}));
  try {
    return await Future(() async {
      final code = await process.exitCode;
      final [out, err] = await said;
      return Done(code, out: out, err: err);
    }).timeout(limit);
  } on TimeoutException {
    process.kill(ProcessSignal.sigkill);
    return null;
  }
}

/// Deletes [path] and all in it, also below a folder that nobody may write
/// (the module cache of Go). What cannot go stays, without an error.
Future<void> removeTree(String path) async {
  Future<int> run(List<String> command) async =>
      (await Process.run(command.first, command.sublist(1))).exitCode;
  final remove = ['/usr/bin/rm', '-rf', '--', path];
  if (await run(remove) == 0) return;
  await run([
    ...['/usr/bin/find', path, '-type', 'd', '!', '-perm', '-u=rwx'],
    ...['-exec', '/usr/bin/chmod', 'u+rwx', '{}', ';'],
  ]);
  await run(remove);
}

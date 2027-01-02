/// Git in the clone of a repo.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

/// Runs git in [folder] and returns its output; null when it failed or took
/// longer than [limit].
Future<String?> git(
  String folder,
  List<String> words, {
  Duration limit = const Duration(seconds: 50),
}) async {
  final Process process;
  try {
    process = await Process.start(
      'git',
      words,
      workingDirectory: folder,
      environment: outsideVenv(Platform.environment)
        ..['GIT_TERMINAL_PROMPT'] = '0',
      includeParentEnvironment: false,
    );
  } on ProcessException {
    return null;
  }
  const codec = Utf8Codec(allowMalformed: true);
  final output = codec.decodeStream(process.stdout);
  unawaited(process.stderr.drain<void>());
  unawaited(process.stdin.close());
  try {
    final code = await process.exitCode.timeout(limit);
    return code == 0 ? await output : null;
  } on TimeoutException {
    process.kill(ProcessSignal.sigkill);
    return null;
  }
}

/// [env] without the Python environment of the server: a hook of another repo
/// must find its own Python.
Map<String, String> outsideVenv(Map<String, String> env) {
  final out = {...env};
  final venv = out.remove('VIRTUAL_ENV') ?? '';
  if (venv.isEmpty) return out;
  final path = (out['PATH'] ?? '').split(':');
  out['PATH'] = path
      .where((part) => part.replaceFirst(RegExp(r'/+$'), '') != '$venv/bin')
      .join(':');
  return out;
}

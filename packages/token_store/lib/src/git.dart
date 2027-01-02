/// Runs git: never longer than half a minute, and never throws.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

const Duration _limit = Duration(seconds: 30);
const Utf8Codec _text = Utf8Codec(allowMalformed: true);

/// What `git -C repo args` prints; null when it fails.
Future<String?> runGit(
  String repo,
  List<String> args, {
  String input = '',
}) async {
  try {
    final git = await Process.start('git', ['-C', repo, ...args]);
    // Git may end before it has read all.
    git.stdin.done.ignore();
    git.stdin.write(input);
    unawaited(git.stdin.close().then((_) {}, onError: (_) {}));
    final output = git.stdout.transform(_text.decoder).join();
    git.stderr.drain<void>().ignore();
    final code = await git.exitCode.timeout(
      _limit,
      onTimeout: () {
        git.kill(ProcessSignal.sigkill);
        return -1;
      },
    );
    final text = await output;
    return code == 0 ? text : null;
  } on ProcessException {
    return null;
  }
}

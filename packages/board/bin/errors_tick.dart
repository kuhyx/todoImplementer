import 'dart:io';

import 'package:board/src/errors/archived.dart';
import 'package:board/src/errors/auto_note.dart';
import 'package:board/src/errors/sources.dart';
import 'package:board/src/errors/tracker.dart';
import 'package:board/src/flock.dart';
import 'package:board/src/notes/client.dart';
import 'package:board/src/notes/task.dart';
import 'package:board/src/places.dart';
import 'package:python_compat/python_compat.dart';

/// `errors_tick` looks once at the errors of every app: it tells the sources
/// what is fixed and keeps one ticket for each open error. It starts no card.
/// It prints one line when it changed something.
Future<void> main(List<String> words) async {
  if (words.isNotEmpty) {
    stderr.writeln('usage: errors_tick');
    exitCode = 2;
    return;
  }
  final env = Platform.environment;
  final root = runRoot(env);
  Directory(root).createSync(recursive: true);
  final alone = Flock('$root/app-errors-tick.lock', create: true);
  // A server that stopped may have left the last run.
  if (!alone.tryLock()) return;
  void warn(String line) => stderr.writeln('app errors: $line');
  final now = secondsOf(DateTime.now());
  try {
    final tracker = Tracker(
      root,
      sources: Sources(env, warn: warn),
      note: AutoNote(root, TodoClient.of(env), add: noteAdder(env)),
      archived: ArchivedRepos(root, env, now: now),
      now: now,
      warn: warn,
    );
    final done = await tracker.run();
    if (done.isNotEmpty) stdout.writeln(pythonJsonEncode({'errors': done}));
  } on TodoError catch (error) {
    warn('$error');
    exitCode = 1;
  }
}

import 'dart:io';

import 'package:board/src/nolimit/nightly.dart';
import 'package:board/src/places.dart';
import 'package:board/src/runs/sweep.dart';
import 'package:python_compat/python_compat.dart';

/// `nolimit_nightly [REPO...]` runs the tests of each repo that is due and
/// writes what each gave as JSON. A named repo runs now, also when it is
/// fresh. A red repo is a ticket, not a failed program.
Future<void> main(List<String> names) async {
  if (names.any((name) => name.startsWith('-'))) {
    final isHelp = names.contains('--help') || names.contains('-h');
    (isHelp ? stdout : stderr).writeln('usage: nolimit_nightly [REPO...]');
    exitCode = isHelp ? 0 : 2;
    return;
  }
  // /tmp is RAM, and its files count as the memory of a step.
  final env = withDiskTemp(Platform.environment);
  if (names.isEmpty) {
    try {
      await sweepRuns(
        env,
        root: runRoot(env),
        apply: true,
        budget: const Duration(minutes: 30),
        say: stderr.writeln,
      );
      // The tests matter more than the free disk.
      // ignore: avoid_catches_without_on_clauses
    } catch (error, trace) {
      stderr.writeln('the nightly sweep of the runs failed: $error\n$trace');
    }
  }
  final results = await Night(env, say: stderr.writeln).run(names);
  stdout.writeln(
    pythonJsonEncode({
      for (final MapEntry(:key, :value) in results.entries) key: value.name,
    }),
  );
}

import 'dart:io';

import 'package:args/args.dart';
import 'package:board/src/places.dart';
import 'package:board/src/runs/sweep.dart';

/// `sweep_runs [--apply]` frees the disk of the runs that rest. Exit 3 says
/// that there is more: run it again.
Future<void> main(List<String> arguments) async {
  final env = Platform.environment;
  final parser = ArgParser()
    ..addFlag('apply', help: 'Delete; without it, only list.', negatable: false)
    ..addOption('after', help: 'Go on after this run, as the last call said.')
    ..addMultiOption('exclude', help: 'A run to leave alone.')
    ..addOption(
      'budget',
      help: 'The seconds of a call, 45 at most.',
      defaultsTo: '20',
    )
    ..addOption(
      'root',
      help: 'The folder of the runs.',
      defaultsTo: runRoot(env),
    )
    ..addFlag('help', abbr: 'h', negatable: false);
  final ArgResults asked;
  final Duration budget;
  try {
    asked = parser.parse(arguments);
    budget = callBudget(asked.option('budget')!);
  } on FormatException catch (error) {
    stderr.writeln('${error.message}\n${parser.usage}');
    exitCode = 2;
    return;
  }
  if (asked.flag('help')) return stdout.writeln(parser.usage);
  exitCode = await sweepRuns(
    env,
    root: asked.option('root')!,
    apply: asked.flag('apply'),
    exclude: asked.multiOption('exclude').toSet(),
    budget: budget,
    after: asked.option('after'),
    say: stdout.writeln,
  );
}

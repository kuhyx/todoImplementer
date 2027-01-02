import 'dart:io';

import 'package:args/args.dart';
import 'package:board/src/nolimit/checkouts.dart';
import 'package:board/src/nolimit/cycle.dart';
import 'package:board/src/nolimit/rebase.dart';
import 'package:board/src/nolimit/steps.dart';
import 'package:board/src/nolimit/tickets.dart';
import 'package:board/src/nolimit/visit.dart';
import 'package:board/src/nolimit/worktree.dart';
import 'package:board/src/places.dart';
import 'package:python_compat/python_compat.dart';

/// `nolimit_tick` visits the next repo of the cycle, then rebases the cards
/// that wait, and writes what happened as JSON. It uses no tokens. The server
/// starts it while no Claude route is open, and closes its stdin to stop it.
Future<void> main(List<String> words) async {
  final parser = ArgParser()
    ..addOption('repo', help: 'visit only this clone in ~/src')
    ..addFlag('push', defaultsTo: true, help: 'push and deploy')
    ..addFlag(
      'until-eof',
      negatable: false,
      help: 'start no new step once stdin ends',
    );
  final ArgResults said;
  try {
    said = parser.parse(words);
  } on FormatException catch (error) {
    stderr.writeln('${error.message}\n${parser.usage}');
    exitCode = 2;
    return;
  }
  var mayGoOn = true;
  if (said.flag('until-eof')) {
    stdin.listen((_) {}, onDone: () => mayGoOn = false);
  }
  final env = withDiskTemp(Platform.environment);
  final trees = Worktrees(env);
  final runner = StepRunner(env, processor: 20, keep: 40);
  final cycle = Cycle(env);
  final repos = checkoutsIn(sourceRoot(env));
  final name = said.option('repo');
  // A program that a restarted server left ends after its step.
  final report = await trees.exclusive(() async {
    final repo = name == null
        ? cycle.next(repos)
        : repos.where((repo) => repo.name == name).firstOrNull;
    final found = <String, Object?>{'repo': repo?.name};
    if (repo != null) {
      final visitor = Visitor(
        trees,
        mayGoOn: () => mayGoOn,
        mayPush: said.flag('push'),
        steps: runner,
      );
      final outcome = await visitor.visit(repo, DateTime.now());
      cycle.finish(repo.name, outcome, DateTime.now());
      found['result'] = outcome.name;
    }
    if (name == null && mayGoOn) {
      final chore = Rebase(runner, Tickets(trees));
      final report = await chore.run(
        runRoot(env),
        DateTime.now(),
        mayGoOn: () => mayGoOn,
      );
      cycle.finishChore('rebase', report, DateTime.now());
      found['rebase'] = report['cards'];
    }
    return found;
  }, '.tick');
  stdout.writeln(pythonJsonEncode(report));
  if (name != null && report['repo'] == null) {
    stderr.writeln('$name: no clone of a repo of kuhy in ${sourceRoot(env)}');
    exitCode = 1;
  }
  // The listener on stdin would keep the program alive.
  await stdout.flush();
  exit(exitCode);
}

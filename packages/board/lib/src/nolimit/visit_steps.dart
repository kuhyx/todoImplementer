/// The steps of one visit, and what ends it before its time.
library;

import 'package:board/src/nolimit/checkouts.dart';
import 'package:board/src/nolimit/steps.dart';
import 'package:board/src/nolimit/tickets.dart';
import 'package:board/src/nolimit/worktree.dart';
import 'package:board/src/places.dart';
import 'package:python_compat/python_compat.dart';

/// How long one step may take.
const Duration kStepLimit = Duration(minutes: 1);

/// How many lines of commands a lister may give.
const int kMaxListed = 100;
const String _prepare = 'commit-prep';

/// What a visit gives; the strip of the board shows it.
enum Outcome {
  /// The deploy is green too.
  deployed,

  /// The remote has the commits; the repo names no deploy.
  pushed,

  /// The gate is green and there was nothing to push.
  green,

  /// A step failed and has a ticket.
  red,

  /// The limit of a minute cut a step, which has a ticket.
  slow,

  /// A Claude route opened, or something outside ended a step.
  stopped,

  /// A repo without a gate: its lint is green.
  readonly,
}

/// Ends a visit with [outcome].
class Ended implements Exception {
  /// With [outcome].
  const new(this.outcome);

  /// What the visit gives.
  final Outcome outcome;
}

/// A red step for a failure outside the limits, as of git.
Step failedStep(String name, String command, String why) =>
    Step(name, command, 1, tail: why);

/// Runs the steps for [repo] in the worktree [tree].
class VisitSteps {
  /// At the time [now]; [mayGoOn] says before each step whether it may start.
  new(
    this.repo,
    this.tree, {
    required this.now,
    required this.mayGoOn,
    required this.runner,
    required this.tickets,
    required this.commands,
    this.limit = kStepLimit,
  });

  /// The repo.
  final Checkout repo;

  /// Its worktree.
  final Tree tree;

  /// When the visit began.
  final DateTime now;

  /// Whether the next step may start.
  final bool Function() mayGoOn;

  /// Where a failure goes.
  final Tickets tickets;

  /// The commands that the CLAUDE.md of the repo names.
  final Map<String, String> commands;

  /// How long one step may take.
  final Duration limit;

  /// Runs each step.
  final StepRunner runner;

  /// Whether a step of the visit itself was red.
  bool isRed = false;

  /// Runs one step and makes no ticket. Throws [Ended] when it may not start,
  /// and when something outside stopped it: the next visit tries it again.
  Future<Step> quiet(
    String name,
    String command, {
    int? keep,
    bool lists = false,
  }) async {
    if (!mayGoOn()) throw const Ended(.stopped);
    final done = await runner.run(
      name,
      command,
      tree.path,
      limit,
      keep: keep,
      lists: lists,
    );
    if (done.isStopped) throw const Ended(.stopped);
    return done;
  }

  /// Makes the ticket of [done], unless it is green.
  Future<void> report(Step done) async {
    if (done.isSlow) await tickets.slow(repo, done, now);
    if (!done.isPassed) await tickets.red(repo, done, now);
  }

  /// Runs one step that the visit can do without; whether it is green.
  Future<bool> attempt(String name, String command) async {
    final done = await quiet(name, command);
    await report(done);
    return done.isPassed;
  }

  /// Makes the visit red for [done], and ends it when [done] is slow.
  Future<Step> judge(Step done) async {
    await report(done);
    if (done.isSlow) throw const Ended(.slow);
    if (!done.isPassed) isRed = true;
    return done;
  }

  /// Runs one step of the visit itself; whether it is green.
  Future<bool> step(String name, String command) async =>
      (await judge(await quiet(name, command))).isPassed;

  /// The commands that [lister] prints, one in each line, with its step.
  Future<(Step, List<String>)> list(String name, String lister) async {
    final done = await quiet(name, lister, keep: kMaxListed, lists: true);
    return (
      done,
      [
        if (done.isPassed)
          for (final line in pythonSplitLines(done.tail))
            if (pythonStrip(line) case final command when command.isNotEmpty)
              command,
      ],
    );
  }

  /// Whether the repo is ready for a commit: a hook may want proof of a test
  /// that is too long for it. The command `commit-prep` sees the staged tree
  /// and prints what gives the proof.
  Future<bool> prepareCommit() async {
    final lister = commands[_prepare];
    if (lister == null) return true;
    if (!await attempt('commit-stage', 'git add -A')) return false;
    final (listed, lines) = await list(_prepare, lister);
    await report(listed);
    if (!listed.isPassed) return false;
    for (final command in lines) {
      if (!await attempt(_prepare, command)) return false;
    }
    return true;
  }

  /// Whether the worktree has the file [path].
  bool has(String path) => isFile('${tree.path}/$path');
}

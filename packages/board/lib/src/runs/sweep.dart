/// Frees the disk of every run that rests. Python: `runner/sweep.py`.
library;

import 'dart:io';

import 'package:board/src/places.dart';
import 'package:board/src/runs/processes.dart';
import 'package:board/src/runs/reap.dart';
import 'package:board/src/runs/scratch.dart';
import 'package:python_compat/python_compat.dart';

/// The exit code for "there is more, run it again".
const int kAgain = 3;

/// The longest budget of one call. A `dart run` holds a build slot for as long
/// as it runs, and no step of the board may take over 60 s: a call with 200 s
/// kept the builds waiting for all of them (bb677886). Call it again instead.
const Duration kLongestCall = Duration(seconds: 45);

/// The budget of one call, from its [seconds]; a [FormatException] says why
/// not.
Duration callBudget(String seconds) {
  final budget = Duration(milliseconds: (double.parse(seconds) * 1000).round());
  if (budget > kLongestCall) {
    throw FormatException(
      'The budget is ${kLongestCall.inSeconds} s at most: run it again while '
      'it exits with $kAgain.',
    );
  }
  return budget;
}

/// The stages that rest for [run]: any, for a part that stopped halfway below
/// an umbrella that is over.
Set<String> _stagesOf(String run) {
  if (nameOf(folderOf(run)) != 'children') return kResting;
  final umbrella = folderOf(folderOf(run));
  final state = stateOf(run);
  final isOver =
      state != null &&
      kOver.contains(stateOf(umbrella)?.stage) &&
      isRested(umbrella) &&
      isRested(run);
  return {...kResting, if (isOver) state.stage};
}

List<String> _runsIn(String root) {
  final cards = foldersIn(root);
  final parts = [for (final card in cards) ...foldersIn('$card/children')];
  // A part comes right after its umbrella.
  String order(String path) => path.replaceAll('/', '\x00');
  return [
    for (final run in [...cards, ...parts])
      if (isFile('$run/state.json')) run,
  ]..sort((a, b) => compareByCodePoint(order(a), order(b)));
}

/// Cleans each resting run in [root], or only says what would go, and writes a
/// line per path with [say]. It starts nothing new after [budget]; then the
/// answer is [kAgain], and the next call goes on [after] the run it names: one
/// call looks at some 120 of 1,000 runs, so from the first one again it would
/// never see the last.
Future<int> sweepRuns(
  Map<String, String> env, {
  required String root,
  required bool apply,
  required Duration budget,
  required void Function(Object line) say,
  Set<String> exclude = const {},
  String? after,
}) async {
  final clock = Stopwatch()..start();
  bool ok() => clock.elapsed <= budget;
  final runs = _runsIn(root)
    ..removeWhere((run) => exclude.contains(nameOf(run)));
  // A run that is gone since then: from the first one.
  final start = runs.indexWhere((run) => nameOf(run) == after) + 1;
  final reaper = Reaper(env, apply: apply);
  for (final (done, run) in runs.indexed.skip(start)) {
    final report = await reaper.clean(run, stages: _stagesOf(run), ok: ok);
    final why = report.refused;
    final isSpent = why == kTaken || !ok();
    if (!isSpent && why.isNotEmpty && !why.startsWith('stage ')) {
      say('left ${nameOf(run)}: $why');
    }
    report.lines(isDone: apply).forEach(say);
    if (isSpent) {
      final last = done == 0 ? '' : ' with --after ${nameOf(runs[done - 1])}';
      say('budget spent after $done of ${runs.length} runs: run it again$last');
      return kAgain;
    }
  }
  if (Directory('$root/nolimit').existsSync()) {
    final gone = await Scratch(
      env,
      apply: apply,
    ).cleanArea('$root/nolimit', live: liveFolders(), ok: ok);
    for (final path in gone) {
      say('${apply ? 'removed' : 'would remove'} $path');
    }
  }
  if (!ok()) {
    final last = runs.isEmpty ? '' : ' with --after ${nameOf(runs.last)}';
    say("budget spent in the night runs' worktrees: run it again$last");
    return kAgain;
  }
  say('${runs.length} runs looked at');
  return 0;
}

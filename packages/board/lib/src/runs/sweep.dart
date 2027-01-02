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
/// answer is [kAgain], and the next call goes on.
Future<int> sweepRuns(
  Map<String, String> env, {
  required String root,
  required bool apply,
  required Duration budget,
  required void Function(Object line) say,
  Set<String> exclude = const {},
}) async {
  final clock = Stopwatch()..start();
  bool ok() => clock.elapsed <= budget;
  final runs = _runsIn(root)
    ..removeWhere((run) => exclude.contains(nameOf(run)));
  final reaper = Reaper(env, apply: apply);
  for (final (done, run) in runs.indexed) {
    final report = await reaper.clean(run, stages: _stagesOf(run), ok: ok);
    final why = report.refused;
    final isSpent = why == kTaken || !ok();
    if (!isSpent && why.isNotEmpty && !why.startsWith('stage ')) {
      say('left ${nameOf(run)}: $why');
    }
    report.lines(isDone: apply).forEach(say);
    if (isSpent) {
      say('budget spent after $done of ${runs.length} runs: run it again');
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
    say("budget spent in the night runs' worktrees: run it again");
    return kAgain;
  }
  say('${runs.length} runs looked at');
  return 0;
}

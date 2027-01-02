/// Brings the worktree of each card that waits to the newest commit of its
/// repo. Python: `nolimit/rebase.py`.
library;

import 'package:board/src/files.dart';
import 'package:board/src/nolimit/checkouts.dart';
import 'package:board/src/nolimit/steps.dart';
import 'package:board/src/nolimit/tickets.dart';
import 'package:board/src/nolimit/visit_steps.dart';
import 'package:board/src/places.dart';
import 'package:board/src/runs/processes.dart';
import 'package:board/src/runs/reap.dart';
import 'package:board/src/runs/scratch.dart';

const Duration _budget = Duration(seconds: 45);

class _Card {
  const new(this.id, this.tree, this.base, this.repo);

  final String id;
  final String tree;
  final String base;
  final String repo;
}

/// The card of [run]; null when it is over, at work or has no worktree.
_Card? _waiting(String run) {
  final state = stateOf(run);
  if (state == null || kOver.contains(state.stage) || hasTurn(run)) return null;
  final said = readJson('$run/state.json');
  if (said case {'worktree': final String tree} when isThere('$tree/.git')) {
    return _Card(
      nameOf(run),
      tree,
      said['base_branch'] is String ? '${said['base_branch']}' : 'main',
      said['repo'] is String ? '${said['repo']}' : nameOf(run),
    );
  }
  return null;
}

/// Rebases the cards that wait.
class Rebase {
  /// With the steps of [_runner].
  const new(this._runner, this._tickets);

  final StepRunner _runner;
  final Tickets _tickets;

  Future<String> _one(_Card card, DateTime now) async {
    Future<Step> run(String name, String command) =>
        _runner.run('rebase$name', command, card.tree, kStepLimit);
    final base = 'origin/${card.base}';
    final status = await run('-status', 'git status --porcelain');
    if (!status.isPassed || status.tail.isNotEmpty) return 'skipped: changes';
    if (!(await run('-fetch', 'git fetch -q origin')).isPassed) {
      return 'skipped: fetch failed';
    }
    final ask = 'git merge-base --is-ancestor $base HEAD';
    if ((await run('-current', ask)).isPassed) return 'current';
    final done = await run('', 'git rebase -q $base');
    if (done.isPassed) return 'rebased';
    await run('-abort', 'git rebase --abort');
    await _tickets.red(
      Checkout('/${nameOf(card.repo)}', card.repo),
      failedStep('rebase', 'rebase ${card.id} onto $base', done.tail),
      now,
    );
    return 'conflict: ticket filed';
  }

  /// Rebases the cards below [root] until its time is over; gives what
  /// happened to each.
  Future<Map<String, Object?>> run(
    String root,
    DateTime now, {
    required bool Function() mayGoOn,
  }) async {
    final clock = Stopwatch()..start();
    final done = <String, Object?>{};
    for (final run in foldersIn(root)) {
      final card = _waiting(run);
      if (card == null) continue;
      if (!mayGoOn() || clock.elapsed > _budget) break;
      done[card.id] = await _one(card, now);
    }
    return {'cards': done};
  }
}

/// One visit of a repo without Claude: fix, bump, test, push and deploy.
/// Python: `nolimit/run.py` says why each step is where it is.
library;

import 'package:board/src/files.dart';
import 'package:board/src/git.dart';
import 'package:board/src/nolimit/bump.dart';
import 'package:board/src/nolimit/checkouts.dart';
import 'package:board/src/nolimit/fixers.dart';
import 'package:board/src/nolimit/setup.dart';
import 'package:board/src/nolimit/steps.dart';
import 'package:board/src/nolimit/tickets.dart';
import 'package:board/src/nolimit/visit_steps.dart';
import 'package:board/src/nolimit/worktree.dart';

const String _commit =
    "git add -A && git commit -q -m 'Apply lint and format autofixes' "
    "-m 'No-limit runner.'";
const String _stampTool = 'scripts/check_gate_stamp.sh';
// A warning on stderr must not become the id of a hook.
const String _stampList =
    r'err=$(mktemp); bash '
    '$_stampTool'
    r' full --list 2>"$err"; rc=$?; '
    r'[ "$rc" -eq 0 ] || cat "$err" >&2; rm -f "$err"; exit "$rc"';
const String _gaps = '.nolimit-gaps.json';
const int _maxGaps = 10;
final RegExp _hookId = RegExp(r'^[A-Za-z0-9][A-Za-z0-9._-]*$');
final RegExp _isNone = RegExp(r'^none[ \t]*\(', caseSensitive: false);

/// The parts of a visit, for the worktree of [_steps].
class _Work {
  const new(this._steps, this._trees, {required this.mayPush});

  final VisitSteps _steps;
  final Worktrees _trees;
  final bool mayPush;

  Tree get _tree => _steps.tree;

  Map<String, String> get _said => _steps.commands;

  Future<Outcome> run() async {
    for (final (name, command) in await setupOf(_trees.env, _tree.path)) {
      if (!await _steps.step(name, command)) return .red;
    }
    final left = await _trees.changesIn(_tree);
    if (left.isNotEmpty) {
      // A lock that is not frozen: the commit of the fixes would take it.
      await _steps.report(
        failedStep('setup-dirty', 'git status --porcelain', left),
      );
      return .red;
    }
    final gate = _said['gate'] ?? _said['test'];
    if (gate == null) {
      final lint = _said['lint'];
      final isGreen = lint == null || await _steps.step('lint', lint);
      await _trees.discard(_tree);
      return isGreen ? .readonly : .red;
    }
    await _fix();
    if (!await _isGreenWithBump(gate) || _steps.isRed) {
      await _trees.discard(_tree);
      return .red;
    }
    await _steps.tickets.resolve(_steps.repo, _steps.now);
    // After the tickets closed: a gap that is still there opens its own again.
    await _findGaps();
    await _trees.reset(_tree);
    if (!mayPush || !await _trees.isAhead(_tree)) return .green;
    return await _publish();
  }

  Future<void> _fix() async {
    for (final (name, command) in fixersOf(_tree.path)) {
      if (!await _steps.step(name, command)) await _trees.discard(_tree);
    }
    if ((await _trees.changesIn(_tree)).isEmpty) return;
    if (await _steps.prepareCommit()) {
      await _steps.step('commit', _commit);
    } else {
      _steps.isRed = true;
    }
  }

  /// Whether the gate is green, with the newest versions or without them. It
  /// runs once when they are good.
  Future<bool> _isGreenWithBump(String gate) async {
    final bump = Bump(_steps, _trees);
    if (!await bump.apply()) {
      return (await _steps.judge(await _gate(gate))).isPassed;
    }
    final both = await _gate(gate);
    if (both.isSlow) await _steps.judge(both);
    if (both.isPassed) return true;
    await bump.undo();
    final base = await _steps.judge(await _gate(gate));
    if (base.isPassed) await bump.blame(both);
    return base.isPassed;
  }

  /// The first step of the gate that is not green, or one that is.
  ///
  /// A gate that is too long for one step has a lister. The stamp tool of a
  /// repo is one: its hook lets only a tree through that the tool tested.
  Future<Step> _gate(String gate) async {
    final hasStamps = _steps.has(_stampTool);
    final lister = hasStamps ? _stampList : _said['gate-steps'];
    if (lister == null) return await _steps.quiet('gate', gate);
    final (listed, lines) = await _steps.list('gate-steps', lister);
    if (!listed.isPassed) return listed;
    final commands = hasStamps ? _stampSteps(lines) : lines;
    if (commands.isEmpty) {
      return failedStep('gate-steps', lister, 'it printed no gate commands');
    }
    for (final command in commands) {
      final done = await _steps.quiet('gate', command);
      if (!done.isPassed) return done;
    }
    return Step('gate', lister, 0);
  }

  List<String> _stampSteps(List<String> lines) {
    final ids = lines.where(_hookId.hasMatch);
    return ids.isEmpty
        ? ['bash $_stampTool write']
        : [for (final id in ids) 'bash $_stampTool step $id'];
  }

  /// Makes a ticket of each file that the tests do not cover, the worst first.
  Future<void> _findGaps() async {
    final command = _said['coverage-gaps'];
    if (command == null || !command.startsWith('coverage-gaps')) return;
    final report = _said['coverage'] ?? 'n/a';
    // Its exit code alone says nothing: with gaps it is often red.
    final made = report.toLowerCase().startsWith('n/a')
        ? null
        : await _steps.quiet('coverage', report);
    if (made != null && made.isSlow) return await _steps.report(made);
    final done = await _steps.quiet(
      'coverage-gaps',
      '$command --json --max-files $_maxGaps > $_gaps; c=\$?; '
          r'[ $c -le 1 ] || exit $c',
    );
    if (!done.isPassed) {
      final cause = !done.isSlow && made != null && !made.isPassed;
      return await _steps.report(cause ? made : done);
    }
    final found = readJson('${_tree.path}/$_gaps');
    await _steps.tickets.gaps(_steps.repo, [
      if (found case {'files': final List<Object?> files})
        for (final file in files)
          if (file case final Map<String, Object?> gap
              when gap['path'] is String)
            gap,
    ], _steps.now);
  }

  Future<Outcome> _publish() async {
    final base = _tree.base;
    final isPushed = await _steps.step(
      'push',
      'git fetch -q origin && '
          'git merge-base --is-ancestor origin/$base HEAD && '
          'git push -q origin HEAD:$base',
    );
    if (!isPushed) return .red;
    final deploy = commandsOf(claudeMd(_tree.path))['deploy'];
    if (deploy == null || _isNone.hasMatch(deploy)) return .pushed;
    return await _deploy(deploy) ? .deployed : .red;
  }

  Future<bool> _deploy(String deploy) async {
    final lister = _said['deploy-steps'];
    if (lister == null) return await _steps.step('deploy', deploy);
    final (listed, commands) = await _steps.list('deploy-steps', lister);
    await _steps.judge(listed);
    if (!listed.isPassed) return false;
    if (commands.isEmpty) {
      await _steps.report(
        failedStep('deploy-steps', lister, 'it printed no deploy commands'),
      );
      return false;
    }
    for (final command in commands) {
      if (!await _steps.step('deploy', command)) return false;
    }
    return true;
  }
}

/// Visits repos in the worktrees [trees].
class Visitor {
  /// Before each step it asks [mayGoOn].
  new(
    this.trees, {
    required this.mayGoOn,
    this.mayPush = true,
    this.limit = kStepLimit,
    StepRunner? steps,
  }) : _runner = steps ?? StepRunner(trees.env, processor: 20, keep: 40);

  /// The worktrees of the board.
  final Worktrees trees;

  /// Whether the next step may start: no Claude route is open.
  final bool Function() mayGoOn;

  /// Whether it pushes and deploys.
  final bool mayPush;

  /// How long one step may take.
  final Duration limit;

  final StepRunner _runner;

  /// Visits [repo] at the time [now].
  Future<Outcome> visit(Checkout repo, DateTime now) =>
      trees.exclusive(() async {
        if (!mayGoOn()) return .stopped;
        final tickets = Tickets(trees);
        try {
          final tree = await trees.prepare(repo, now);
          final steps = VisitSteps(
            repo,
            tree,
            now: now,
            mayGoOn: mayGoOn,
            runner: _runner,
            tickets: tickets,
            commands: commandsOf(claudeMd(tree.path)),
            limit: limit,
          );
          return await _Work(steps, trees, mayPush: mayPush).run();
        } on Ended catch (end) {
          return end.outcome;
        } on GitError catch (error) {
          final step = failedStep('git', 'git fetch/worktree', error.message);
          await tickets.red(repo, step, now);
          return .red;
        }
      }, repo.name);
}

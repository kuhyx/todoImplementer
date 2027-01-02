/// Frees the disk of a run that rests: its worktrees, the branches that
/// landed, its installs. Python: `runner/reap.py`.
library;

import 'package:board/src/files.dart';
import 'package:board/src/git.dart';
import 'package:board/src/places.dart';
import 'package:board/src/process.dart';
import 'package:board/src/runs/processes.dart';
import 'package:board/src/runs/scratch.dart';
import 'package:board/src/runs/units.dart';

/// The stages of a run that nobody goes on with by itself.
const Set<String> kOver = {'shipped', 'cancelled', 'done_manually'};

/// The stages of a run that rests.
const Set<String> kResting = {...kOver, 'failed'};

/// Why a run was left when the caller said stop.
const String kTaken = 'taken again';
const List<String> _pending = [
  ...['inbox.json', 'start-when-free.json', 'done-manually.json'],
];
const Duration _removeLimit = Duration(minutes: 10);

/// What `state.json` of a run says; null when it says nothing.
({String stage, DateTime updated})? stateOf(String run) {
  final said = readJson('$run/state.json');
  if (said is! Map<String, Object?>) return null;
  final stage = said['stage'];
  final updated = said['updated'] ?? 0;
  if (stage is! String || updated is! num) return null;
  return (
    stage: stage,
    updated: DateTime.fromMillisecondsSinceEpoch((updated * 1000).round()),
  );
}

/// Whether nothing changed the state of [run] for [kRest].
bool isRested(String run) {
  final state = stateOf(run);
  return state != null &&
      state.updated.millisecondsSinceEpoch > 0 &&
      hasRested(state.updated);
}

/// What the cleanup did to one run, or would do.
class Report {
  /// Nothing yet, for [run].
  new(this.run);

  /// The folder of the run.
  final String run;

  /// Why nothing more was done; empty when all was looked at.
  String refused = '';

  /// The worktrees that went.
  final List<String> removed = [];

  /// The installs and the build output that went.
  final List<String> payload = [];

  /// The branches that went: they landed.
  final List<String> branches = [];

  /// The branches with commits that no remote has.
  final List<String> kept = [];

  /// What stayed, each with the reason.
  final List<String> skipped = [];

  /// The report as lines; [isDone] when it happened.
  List<String> lines({required bool isDone}) {
    final name = nameOf(run);
    return [
      for (final path in [...removed, ...payload])
        '${isDone ? 'removed' : 'would remove'} $path',
      for (final branch in branches)
        '${isDone ? 'deleted' : 'would delete'} branch $branch ($name)',
      for (final branch in kept)
        'kept branch $branch ($name): commits no remote has',
      for (final why in skipped) 'skipped $why',
    ];
  }
}

/// Cleans runs with the programs of [env].
class Reaper {
  /// With [apply] off it only says what would go.
  const new(this.env, {required this.apply});

  /// The environment.
  final Map<String, String> env;

  /// Whether it deletes.
  final bool apply;

  /// Why [run] must stay as it is now; empty when it may be cleaned.
  String refusal(String run, Set<String> stages, {bool folders = true}) {
    final state = stateOf(run);
    if (state == null) return 'no state';
    if (!stages.contains(state.stage)) return 'stage ${state.stage}';
    if (hasTurn(run)) return 'a turn is live';
    for (final name in _pending) {
      if (isThere('$run/$name')) return '$name waits';
    }
    if (folders && liveFolders().any((folder) => isIn(folder, run))) {
      return 'a live process works in it';
    }
    return '';
  }

  /// Cleans [run] when its stage is one of [stages]. It asks [ok] before each
  /// worktree: somebody may take the run meanwhile.
  Future<Report> clean(
    String run, {
    required bool Function() ok,
    Set<String> stages = kResting,
  }) async {
    final report = Report(run)..refused = refusal(run, stages, folders: false);
    if (report.refused.isNotEmpty) return report;
    // A server that a session left would hold the run for ever.
    final units = await unitsIn(env, run);
    if (apply && units.isNotEmpty) await stopUnits(env, units);
    final helpers = helpersOf(env['HOME'] ?? '/root', nameOf(run));
    if (apply && helpers.isNotEmpty) await stopHelpers(helpers);
    report.refused = refusal(run, stages);
    if (report.refused.isNotEmpty) return report;
    for (final tree in foldersIn(run)) {
      if (!nameOf(tree).startsWith('wt')) continue;
      if (!ok()) return report..refused = kTaken;
      await _worktree(tree, report);
    }
    for (final path in foldersIn(run)) {
      final isInstall =
          const {'node_modules', 'userbase'}.contains(nameOf(path)) ||
          isFile('$path/pyvenv.cfg');
      if (!isInstall) continue;
      report.payload.add(path);
      if (apply) await removeTree(path);
    }
    if (isRested(run)) {
      final isWhole = await Scratch(env, apply: apply).clean(
        run,
        ok: ok,
        worktree: (tree) => _worktree(tree, report),
        gone: {...report.removed, ...report.payload},
        removed: report.payload,
        skipped: report.skipped,
      );
      if (!isWhole) report.refused = kTaken;
    }
    return report;
  }

  Future<String> _git(
    String folder,
    List<String> words, {
    bool check = true,
    Duration limit = kGitLimit,
  }) async {
    final done = await runGit(
      folder,
      words,
      env: env,
      check: check,
      limit: limit,
    );
    return done.out.trim();
  }

  Future<void> _worktree(String tree, Report report) async {
    void skip(Object why) => report.skipped.add('$tree: $why');
    if (!isFile('$tree/.git') || isLink('$tree/.git')) {
      return skip('not a worktree');
    }
    try {
      final done = await runGit(
        tree,
        [
          ...['rev-parse', '--path-format=absolute', '--git-common-dir'],
        ],
        env: env,
        check: false,
      );
      final repo = done.out.trim();
      if (done.code != 0 || !isRealFolder(repo) || isIn(repo, tree)) {
        return skip('no repo owns it');
      }
      if ((await _git(tree, ['status', '--porcelain'])).isNotEmpty) {
        return skip('uncommitted changes');
      }
      final branch = await _git(tree, [
        ...['symbolic-ref', '-q', '--short', 'HEAD'],
      ], check: false);
      final isLanded = await _hasLanded(
        repo,
        branch.isEmpty ? await _git(tree, ['rev-parse', 'HEAD']) : branch,
      );
      // Only the worktree itself holds such commits.
      if (branch.isEmpty && !isLanded) return skip('commits on no branch');
      if (apply) {
        await _git(repo, [
          ...['--git-dir=$repo', 'worktree', 'remove', '--force', tree],
        ], limit: _removeLimit);
        await _git(repo, ['--git-dir=$repo', 'worktree', 'prune']);
      }
      report.removed.add(tree);
      if (!branch.startsWith('todo/')) return;
      if (!isLanded) return report.kept.add(branch);
      if (apply) await _git(repo, ['--git-dir=$repo', 'branch', '-D', branch]);
      report.branches.add(branch);
    } on GitError catch (error) {
      skip(error);
    }
  }

  /// Whether each commit of [branch] is on a remote, or its change is on the
  /// main branch of origin.
  Future<bool> _hasLanded(String repo, String branch) async {
    Future<String> ask(List<String> words, {bool check = true}) =>
        _git(repo, ['--git-dir=$repo', ...words], check: check);
    final own = await ask(['rev-list', branch, '--not', '--remotes']);
    if (own.isEmpty) return true;
    final head = await ask([
      ...['symbolic-ref', '-q', 'refs/remotes/origin/HEAD'],
    ], check: false);
    for (final main in [
      if (head.isNotEmpty) head,
      ...['refs/remotes/origin/main', 'refs/remotes/origin/master'],
    ]) {
      final found = await ask([
        ...['rev-parse', '-q', '--verify', main],
      ], check: false);
      if (found.isEmpty) continue;
      final cherry = await ask(['cherry', main, branch]);
      return !cherry.split('\n').any((line) => line.startsWith('+'));
    }
    return false;
  }
}

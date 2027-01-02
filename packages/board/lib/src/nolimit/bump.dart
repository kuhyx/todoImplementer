/// The newest versions of what a repo depends on, kept only when its gate
/// stays green with them. Python: `nolimit/bump.py`.
library;

import 'package:board/src/git.dart';
import 'package:board/src/nolimit/setup.dart';
import 'package:board/src/nolimit/steps.dart';
import 'package:board/src/nolimit/visit_steps.dart';
import 'package:board/src/nolimit/worktree.dart';
import 'package:board/src/places.dart';
import 'package:board/src/shell_words.dart';

const String _gate = 'scripts/check_dependency_freshness.sh';
const String _script = '.claude/scripts/apply_dep_pins.py';
const List<(String lock, String name, String command)> _locks = [
  ('uv.lock', 'bump-uv', 'uv lock --quiet'),
  (
    'pnpm-lock.yaml',
    'bump-pnpm',
    'pnpm install --lockfile-only --reporter=silent',
  ),
  ('pubspec.lock', 'bump-pub', 'flutter pub get'),
];
const String _commit =
    "git add -A && git commit -q -m 'Bump dependency pins to the newest "
    "stable' -m 'No-limit runner.'";

/// Bumps the versions in the worktree of [_steps].
class Bump {
  /// With the worktrees [_trees].
  const new(this._steps, this._trees);

  final VisitSteps _steps;
  final Worktrees _trees;

  String get _path => _steps.tree.path;

  /// Installs what the locks ask for; whether that was green.
  Future<bool> _install(String prefix) async {
    for (final (name, command) in await setupOf(_trees.env, _path)) {
      if (!await _steps.attempt('$prefix-$name', command)) return false;
    }
    return true;
  }

  Future<List<String>> _lines(List<String> words) async {
    final said = await runGit(_path, words, env: _trees.env, check: false);
    return said.out.split('\n').where((line) => line.isNotEmpty).toList();
  }

  /// The folders whose [lock] must follow: each near the top, and a deeper one
  /// above a file that changed.
  Future<List<String>> _foldersOf(String lock) async {
    final changed = await _lines(['diff', '--name-only', 'HEAD']);
    final deep = await _lines(['ls-files', '--', ':(glob)*/*/**/$lock']);
    return [
      ...await lockedFolders(_trees.env, _path, lock),
      for (final folder in deep.map(folderOf))
        if (changed.any((path) => path.startsWith('$folder/'))) folder,
    ];
  }

  Future<bool> _relock() async {
    for (final (lock, name, command) in _locks) {
      for (final folder in await _foldersOf(lock)) {
        final full = commandIn(_path, folder, command);
        if (!await _steps.attempt(name, full)) return false;
      }
    }
    return true;
  }

  /// Bumps, installs and makes one commit; whether there is a commit. A
  /// failure has a ticket, and its changes are gone.
  Future<bool> apply() async {
    if (!_steps.has(_gate)) return false;
    final script = '${_trees.env['HOME']}/$_script';
    if (!isFile(script)) {
      await _steps.report(
        failedStep('bump', 'apply_dep_pins.py', '$script is missing'),
      );
      return false;
    }
    // 1 is a pin that waits for a human, 2 a registry that gave no answer.
    final command = 'python3 ${shellQuote(script)} . ; c=\$?; [ \$c -le 2 ]';
    if (!await _steps.attempt('bump', command)) {
      await _trees.reset(_steps.tree);
      return false;
    }
    if ((await _trees.changesIn(_steps.tree)).isEmpty) return false;
    final isDone =
        await _relock() &&
        await _install('bump') &&
        await _steps.prepareCommit() &&
        await _steps.attempt('bump-commit', _commit);
    if (!isDone) {
      await _trees.reset(_steps.tree);
      await _install('restore');
    }
    return isDone;
  }

  /// Drops the commit and installs the old versions again.
  Future<void> undo() async {
    await _trees.reset(_steps.tree, to: 'HEAD~1');
    await _install('restore');
  }

  /// Makes a ticket of the red gate [done]: without the bump it was green.
  Future<void> blame(Step done) => _steps.report(done.renamed('bump'));
}

/// The board's own worktree of a repo. Python: `nolimit/worktree.py`.
library;

import 'dart:io';

import 'package:board/src/flock.dart';
import 'package:board/src/git.dart';
import 'package:board/src/nolimit/checkouts.dart';
import 'package:board/src/places.dart';
import 'package:board/src/process.dart';
import 'package:python_compat/python_compat.dart';

const Duration _limit = Duration(seconds: 60);
const String _lock = '.lock';
// A blip of the network costs less than a second.
const List<Duration> _waits = [
  Duration(milliseconds: 250),
  Duration(milliseconds: 500),
];
const List<String> _blips = [
  'could not resolve host',
  'failed to connect',
  'connection timed out',
  'connection reset',
  'connection refused',
  'network is unreachable',
  'temporary failure in name resolution',
  'early eof',
];

/// Whether git failed because of a blip of the network.
bool _isBlip(String text) {
  final said = text.toLowerCase();
  return !said.contains('timed out after') && _blips.any(said.contains);
}

/// A worktree that stands at the newest commit of its repo.
class Tree {
  /// In [path], from the branch [base] of the remote.
  const new(this.path, this.base);

  /// Its folder.
  final String path;

  /// The default branch of the remote.
  final String base;
}

/// The worktrees below the folder of the runs. The clone of kuhy sees only a
/// fetch and a new worktree: both write in `.git` alone.
class Worktrees {
  /// With the environment [env].
  const new(this.env);

  /// The environment.
  final Map<String, String> env;

  /// Where all of them are.
  String get home => '${runRoot(env)}/nolimit';

  Future<Done> _git(String folder, List<String> words, {bool check = true}) =>
      runGit(folder, words, env: env, check: check, limit: _limit);

  /// Runs [work] while no other program visits [repo]. Without a repo: while
  /// no other program writes the files that all repos share.
  Future<T> exclusive<T>(Future<T> Function() work, [String repo = '']) {
    Directory(home).createSync(recursive: true);
    return withFlock('$home/$_lock${repo.isEmpty ? '' : '.$repo'}', work);
  }

  /// Gets the newest commits of [clone], also after a blip of the network.
  Future<void> fetch(String clone) async {
    for (final wait in [..._waits, null]) {
      try {
        await _git(clone, ['fetch', '-q', 'origin']);
        return;
      } on GitError catch (error) {
        if (wait == null || !_isBlip(error.message)) rethrow;
        await Future<void>.delayed(wait);
      }
    }
  }

  Future<String> _defaultOf(String clone) async {
    final said = await _git(clone, [
      ...['symbolic-ref', '-q', '--short', 'refs/remotes/origin/HEAD'],
    ], check: false);
    final name = pythonStrip(said.out).replaceFirst(RegExp('^origin/'), '');
    return said.code == 0 && name.isNotEmpty ? name : 'main';
  }

  /// The worktree of [repo] at its newest commit, on the branch of the day
  /// [now]. Throws a [GitError].
  Future<Tree> prepare(Checkout repo, DateTime now) async {
    await fetch(repo.path);
    final base = await _defaultOf(repo.path);
    final day = now.toLocal().toIso8601String().substring(0, 10);
    final branch = 'nolimit/$day';
    final path = '$home/${repo.name}';
    final start = 'origin/$base';
    if (isFile('$path/.git')) {
      await _git(path, ['checkout', '-q', '-f', '-B', branch, start]);
      // What git ignores stays, as node_modules.
      await _git(path, ['clean', '-fdq']);
    } else {
      Directory(home).createSync(recursive: true);
      // The name of a folder that is gone would stop the next command.
      await _git(repo.path, ['worktree', 'prune']);
      await _git(repo.path, [
        ...['worktree', 'add', '-q', '-f', '-B', branch, path, start],
      ]);
    }
    await _dropOld(path, branch);
    return Tree(path, base);
  }

  /// Deletes the branches of other days.
  Future<void> _dropOld(String path, String branch) async {
    final said = await _git(path, [
      ...['for-each-ref', '--format=%(refname:short)', 'refs/heads/nolimit/'],
    ]);
    final old = [
      for (final name in said.out.split('\n'))
        if (name.isNotEmpty && name != branch) name,
    ];
    if (old.isNotEmpty) await _git(path, ['branch', '-q', '-D', ...old]);
  }

  /// The commit of [tree].
  Future<String> commitOf(Tree tree) async =>
      pythonStrip((await _git(tree.path, ['rev-parse', 'HEAD'])).out);

  /// What a commit would take in [tree]; empty when nothing changed.
  Future<String> changesIn(Tree tree) async =>
      pythonStrip((await _git(tree.path, ['status', '--porcelain'])).out);

  /// Whether [tree] has a commit that the remote has not.
  Future<bool> isAhead(Tree tree) async {
    final range = 'origin/${tree.base}..HEAD';
    final said = await _git(tree.path, ['rev-list', '--count', range]);
    return !const {'', '0'}.contains(pythonStrip(said.out));
  }

  /// Goes back to the commit [to], here the newest of [tree], and drops each
  /// change after it.
  Future<void> reset(Tree tree, {String to = 'HEAD'}) async {
    await _git(tree.path, ['reset', '-q', '--hard', to]);
    await _git(tree.path, ['clean', '-fdq']);
  }

  /// Drops each commit and change in [tree].
  Future<void> discard(Tree tree) => reset(tree, to: 'origin/${tree.base}');
}

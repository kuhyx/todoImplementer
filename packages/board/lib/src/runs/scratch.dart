/// Frees what the sessions of a rested run left beside its worktrees. Python:
/// `runner/scratch.py`.
library;

import 'dart:io';

import 'package:board/src/git.dart';
import 'package:board/src/places.dart';
import 'package:board/src/process.dart';
import 'package:board/src/text.dart';
import 'package:python_compat/python_compat.dart';

/// How long after its last change a run counts as rested.
const Duration kRest = Duration(days: 1);
const int _depth = 5;
const int _big = 100 << 20;
const Set<String> _keep = {
  ...{'shots', 'logs', 'evidence', 'inbox', 'attachments', 'children'},
  ...{'deploy', 'handoff', 'gate', 'research', 'brief', 'pi-sessions', 'apk'},
};
const Set<String> _built = {
  ...{'node_modules', '.dart_tool', 'build', 'target', '.gradle'},
  ...{'__pycache__', '.godot', '.venv'},
  ...{'.mypy_cache', '.pytest_cache', '.ruff_cache'},
};
const Set<String> _his = {'inbox', 'attachments', 'children'};
const List<String> _dumps = ['.apk', '.aab', '.raw'];

/// Whether [time] is longer ago than [kRest].
bool hasRested(DateTime time) => DateTime.now().difference(time) > kRest;

List<FileSystemEntity> _entries(String path) {
  try {
    return Directory(path).listSync(followLinks: false);
  } on FileSystemException {
    return const [];
  }
}

/// The folders in [path], without links.
List<String> foldersIn(String path) => [
  for (final entry in _entries(path))
    if (entry is Directory) entry.path,
]..sort(compareByCodePoint);

/// The git trees at or below [top], without those inside another one.
List<String> treesIn(String top, [int depth = _depth]) {
  if (isThere('$top/.git')) return [top];
  if (depth <= 0) return [];
  return [
    for (final folder in foldersIn(top))
      if (!_built.contains(nameOf(folder))) ...treesIn(folder, depth - 1),
  ];
}

/// Cleans the folders of runs with the git of [env].
class Scratch {
  /// With [apply] off it only says what would go.
  const new(this.env, {required this.apply});

  /// The environment.
  final Map<String, String> env;

  /// Whether it deletes.
  final bool apply;

  Future<String> _git(String folder, List<String> words, {bool check = true}) =>
      runGit(folder, words, env: env, check: check).then((done) => done.out);

  Future<bool> _says(String folder, List<String> words, {bool check = true}) =>
      _git(folder, words, check: check).then((out) => out.trim().isNotEmpty);

  /// Why [clone] may hold work that is nowhere else; empty when it does not.
  Future<String> whyKept(String clone, String run) async {
    if (await _says(clone, ['status', '--porcelain'])) {
      return 'uncommitted changes';
    }
    if (await _says(clone, ['stash', 'list'], check: false)) return 'a stash';
    final trees = await _git(clone, ['worktree', 'list', '--porcelain']);
    if ('worktree '.allMatches(trees).length > 1) return 'it has worktrees';
    Future<bool> isAhead([List<String> known = const []]) => _says(clone, [
      ...['rev-list', '-n1', '--all', '--not', '--remotes', ...known],
    ]);
    // It asks the remote only when it has to.
    if (await isAhead() && await isAhead(await _tagsOfOrigin(clone))) {
      return 'commits no remote has';
    }
    final said = await _git(clone, [
      ...['remote', 'get-url', 'origin'],
    ], check: false);
    final url = said.trim();
    final path = url.startsWith('file://') ? url.substring(7) : url;
    return url.isEmpty || isIn(path, run) ? 'no remote outside the run' : '';
  }

  /// The tags that origin has too: they came with the clone.
  Future<List<String>> _tagsOfOrigin(String clone) async {
    final mine = await _git(clone, [
      ...['for-each-ref', '--format=%(objectname) %(refname)', 'refs/tags'],
    ], check: false);
    if (mine.trim().isEmpty) return [];
    final there = await _git(clone, [
      ...['ls-remote', '--tags', 'origin'],
    ], check: false);
    final known = there.replaceAll('\t', ' ').split('\n').toSet();
    return [
      for (final line in mine.trim().split('\n'))
        if (known.contains(line)) line.split(' ')[1],
    ];
  }

  /// Cleans the own folders of the sessions of [run]; false when [ok] said
  /// stop. What goes is added to [removed], what stays to [skipped].
  ///
  /// [gone] has what the caller removed, [worktree] removes one.
  Future<bool> clean(
    String run, {
    required Future<void> Function(String path) worktree,
    required bool Function() ok,
    required Set<String> gone,
    required List<String> removed,
    required List<String> skipped,
  }) async {
    Future<void> drop(String path) async {
      removed.add(path);
      if (apply) await removeTree(path);
    }

    for (final top in foldersIn(run)) {
      if (_keep.contains(nameOf(top)) || gone.contains(top)) continue;
      for (final tree in treesIn(top)) {
        if (!ok()) return false;
        if (isFile('$tree/.git')) {
          // The caller took the worktrees `wt*` of the run itself.
          final isTaken =
              nameOf(tree).startsWith('wt') && folderOf(tree) == run;
          if (!isTaken) await worktree(tree);
          continue;
        }
        String why;
        try {
          why = await whyKept(tree, run);
        } on GitError catch (error) {
          why = '$error';
        }
        if (why.isEmpty) {
          await drop(tree);
        } else {
          skipped.add('$tree: $why');
        }
      }
      if (!ok()) return false;
      for (final path in await builtIn(top)) {
        await drop(path);
      }
      if (!Directory(top).existsSync() || await _sizeOf(top) <= _big) continue;
      final stay = treesIn(top);
      if (stay.length == 1 && stay.single == top) continue;
      removed.add('$top${stay.isEmpty ? '' : ' (its git trees stay)'}');
      if (apply) await _allBut(top, stay);
    }
    for (final path in _dumpsIn(run, isTop: true)) {
      removed.add(path);
      if (apply && isThere(path)) File(path).deleteSync();
    }
    return true;
  }

  /// The build output below [top]; in a git tree only what that one ignores.
  Future<List<String>> builtIn(String top, [String? outer]) async {
    final tree = isThere('$top/.git') ? top : outer;
    final found = <String>[];
    for (final folder in foldersIn(top)) {
      if (nameOf(folder) == '.git') continue;
      final isOutput =
          _built.contains(nameOf(folder)) || isFile('$folder/pyvenv.cfg');
      if (isOutput && (tree == null || await _isIgnored(tree, folder))) {
        found.add(folder);
      } else {
        found.addAll(await builtIn(folder, tree));
      }
    }
    return found;
  }

  Future<bool> _isIgnored(String tree, String path) async {
    final words = ['check-ignore', '-q', path];
    final done = await runGit(tree, words, env: env, check: false);
    if (done.code == 0 || done.code == 1) return done.code == 0;
    // Its repo is gone; its own .gitignore files still tell.
    return await withTemp(env, (empty) async {
      await runGit(tree, ['init', '-q', empty], env: env);
      final asked = await runGit(
        tree,
        [
          ...['--git-dir', '$empty/.git', '--work-tree', tree, ...words],
        ],
        env: env,
        check: false,
      );
      return asked.code == 0;
    });
  }

  /// Removes what builds and checks wrote in [tree]. Its installs stay: they
  /// are links into the shared caches.
  Future<void> dropOutput(String tree) async {
    for (final path in await builtIn(tree)) {
      if (nameOf(path) == 'node_modules' || isFile('$path/pyvenv.cfg')) {
        continue;
      }
      await removeTree(path);
    }
  }

  /// Removes the build output of each worktree in [area] that rested and that
  /// none of the folders [live] is in; gives what went.
  Future<List<String>> cleanArea(
    String area, {
    required List<String> live,
    required bool Function() ok,
  }) async {
    final removed = <String>[];
    for (final tree in foldersIn(area)) {
      if (live.any((folder) => isIn(folder, tree)) ||
          !hasRested(await _touched(tree))) {
        continue;
      }
      for (final path in await builtIn(tree)) {
        if (!ok()) return removed;
        removed.add(path);
        if (apply) await removeTree(path);
      }
    }
    return removed;
  }

  /// When git last wrote the index of [tree], or something changed right in it.
  Future<DateTime> _touched(String tree) async {
    final index = await _git(tree, [
      ...['rev-parse', '--path-format=absolute', '--git-path', 'index'],
    ], check: false);
    final times = [
      for (final path in [
        tree,
        if (index.trim().isNotEmpty) index.trim(),
        for (final entry in _entries(tree))
          if (entry is! Link) entry.path,
      ])
        if (isThere(path)) FileStat.statSync(path).modified,
    ];
    return times.reduce((a, b) => a.isAfter(b) ? a : b);
  }

  /// The bytes that [top] takes on the disk.
  Future<int> _sizeOf(String top) async {
    final done = await Process.run('/usr/bin/du', ['-s', '-B1', '--', top]);
    return int.tryParse('${done.stdout}'.split('\t').first) ?? 0;
  }

  Future<void> _allBut(String top, List<String> stay) async {
    if (stay.contains(top)) return;
    if (!stay.any((tree) => isIn(tree, top))) return await removeTree(top);
    for (final entry in _entries(top)) {
      if (entry is Directory) {
        await _allBut(entry.path, stay);
      } else if (entry.existsSync() || entry is Link) {
        entry.deleteSync();
      }
    }
  }
}

/// The big files below [top]: none of his own, none of a git tree that stays.
Iterable<String> _dumpsIn(String top, {bool isTop = false}) sync* {
  for (final entry in _entries(top)) {
    final name = nameOf(entry.path);
    if (entry is Directory) {
      final isHis = isTop && _his.contains(name);
      if (!isHis && !isThere('${entry.path}/.git')) yield* _dumpsIn(entry.path);
    } else if (_dumps.any((end) => withoutEnd(name, end) != name) &&
        !_dumps.contains(name) &&
        !FileSystemEntity.isDirectorySync(entry.path)) {
      yield entry.path;
    }
  }
}

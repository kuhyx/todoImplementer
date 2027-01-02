/// The packages that a worktree needs before its tests. Python:
/// `nolimit/fixes.py`.
library;

import 'dart:io';

import 'package:board/src/git.dart';
import 'package:board/src/places.dart';
import 'package:board/src/shell_words.dart';
import 'package:python_compat/python_compat.dart';

const List<(String lock, String name, String command)> _installs = [
  (
    'pnpm-lock.yaml',
    'setup-pnpm',
    'pnpm install --frozen-lockfile --prefer-offline --reporter=silent',
  ),
  (
    'package-lock.json',
    'setup-npm',
    'npm ci --prefer-offline --no-audit --no-fund --loglevel=error',
  ),
  ('uv.lock', 'setup-uv', 'uv sync --frozen --quiet'),
  ('pubspec.lock', 'setup-pub', 'flutter pub get --enforce-lockfile'),
];

/// The folders with a [lock] in [tree]: the top, then those right below it.
///
/// A lock that git ignores does not count: an old build wrote it, and it no
/// longer fits once the repo moved on.
Future<List<String>> lockedFolders(
  Map<String, String> env,
  String tree,
  String lock,
) async {
  final below = [
    for (final entry in Directory(tree).listSync())
      if (!nameOf(entry.path).startsWith('.'))
        if (isThere('${entry.path}/$lock')) nameOf(entry.path),
  ]..sort(compareByCodePoint);
  final found = <String>[];
  for (final folder in [if (isFile('$tree/$lock')) '.', ...below]) {
    final asked = await runGit(
      tree,
      ['check-ignore', '-q', '--', '$folder/$lock'],
      env: env,
      check: false,
    );
    if (asked.code != 0) found.add(folder);
  }
  return found;
}

/// [command] for a shell in [tree] that runs it in [folder].
///
/// A folder with an `.fvmrc` names its own Flutter: the lock fits no other.
String commandIn(String tree, String folder, String command) {
  final hasOwn = isFile('$tree/$folder/.fvmrc') || isFile('$tree/.fvmrc');
  final full = hasOwn && command.startsWith('flutter ')
      ? 'fvm $command'
      : command;
  return folder == '.' ? full : 'cd ${shellQuote(folder)} && $full';
}

/// The installs that the locks in [tree] ask for, as names and commands.
Future<List<(String, String)>> setupOf(
  Map<String, String> env,
  String tree,
) async {
  final found = <(String, String)>[];
  for (final (lock, name, command) in _installs) {
    for (final folder in await lockedFolders(env, tree, lock)) {
      found.add((
        folder == '.' ? name : '$name-$folder',
        commandIn(tree, folder, command),
      ));
    }
  }
  return found;
}

/// Which lock a command waits for. Python: `runner/lanes.py`.
library;

import 'dart:convert';
import 'dart:io';

import 'package:board/src/places.dart';
import 'package:board/src/shell_words.dart';

/// What a command waits for.
enum Lane {
  /// A place among the builds.
  heavy,

  /// The one place for linters.
  light,

  /// Nothing: it only installs packages.
  free,
}

const Set<String> _lightTools = {
  ...{'ruff', 'mypy', 'pyright', 'shellcheck', 'shfmt', 'black', 'isort'},
  ...{'flake8', 'pylint', 'bandit', 'codespell', 'yamllint', 'actionlint'},
  ...{'markdownlint', 'eslint', 'prettier', 'coverage'},
  ...{'git', 'head', 'tail', 'grep', 'wc', 'sort', 'cat'},
};
const Set<String> _wrappers = {
  ...{'capped.sh', 'nice', 'ionice', 'env', 'timeout', 'uv'},
  ...{'python', 'python3'},
};
const Set<String> _shells = {'bash', 'sh'};
const Set<String> _lightScripts = {'scripts/check_repo_contract.sh'};
const Set<String> _separators = {';', '&&', '||', '|'};
const int _scriptCap = 64000;
const String _tools =
    'flutter|dart|gradlew?|java|mvn|pnpm|npm|npx|yarn|vite|vitest|jest|cargo'
    '|rustc|go|make|cmake|ninja|godot|pytest|uv|tsc|node|astro|webpack|docker'
    '|xcodebuild';
final RegExp _install = RegExp(
  '^(?:uv sync|(?:fvm )?(?:flutter|dart) pub get|pnpm (?:install|i)|npm ci)'
  r'(?: --?[\w-]+(?:=\S+)?)*$',
);
final RegExp _redirect = RegExp(r'^(?:[<>][<>&]*|&[<>&]+)$');
final RegExp _onlySigns = RegExp(r'^[();<>|&]*$');
final RegExp _assignment = RegExp(r'^[A-Za-z_]\w*=');
final RegExp _heavyWord = RegExp('\\b(?:$_tools)\\b', caseSensitive: false);
final RegExp _heavyHook = RegExp(
  '\\b(?:$_tools|build|builds|test|tests)\\b',
  caseSensitive: false,
);
final RegExp _hookField = RegExp(
  r'^\s*(?:-\s+)?(?:id|name|entry|language):\s*(.*)$',
);

String? _text(String path) {
  try {
    return utf8.decode(File(path).readAsBytesSync(), allowMalformed: true);
  } on FileSystemException {
    return null;
  }
}

/// Whether a script of the repo names no build tool outside its comments.
bool _isLightScript(String path) {
  final text = _text(path);
  if (text == null || File(path).lengthSync() > _scriptCap) return false;
  return const LineSplitter()
      .convert(text)
      .where((line) => !line.trimLeft().startsWith('#'))
      .every((line) => !_heavyWord.hasMatch(line));
}

bool _isLightHook(String entry, String folder) {
  if (_heavyHook.hasMatch(entry)) return false;
  try {
    return shellWords(entry)
        .map((word) => word.startsWith('/') ? word : '$folder/$word')
        .where(isFile)
        .every(_isLightScript);
  } on FormatException {
    return false;
  }
}

/// Whether no hook of the repo builds or tests. Without hooks: false.
bool hasLightHooks(String folder) {
  final text = _text('$folder/.pre-commit-config.yaml');
  if (text == null) return false;
  return const LineSplitter().convert(text).every((line) {
    final found = _hookField.firstMatch(line);
    return found == null ||
        _isLightHook(found[1]!.split(' #').first.trim(), folder);
  });
}

List<String> _withoutValues(List<String> words) =>
    words.skipWhile(_assignment.hasMatch).toList();

List<String> _withoutFlags(List<String> words) =>
    words.skipWhile((word) => word.startsWith('-')).toList();

/// [all] from its own program on, without `timeout 50`, `uv run` and such.
List<String> _peeled(List<String> all) {
  var words = _withoutValues(all);
  while (words.isNotEmpty && _wrappers.contains(nameOf(words.first))) {
    var rest = words.sublist(1);
    switch (nameOf(words.first)) {
      case 'timeout':
        while (rest.isNotEmpty && rest.first.startsWith('-')) {
          final hasValue = rest.first == '-k' || rest.first == '-s';
          rest = rest.skip(hasValue ? 2 : 1).toList();
        }
        rest = rest.skip(1).toList(); // How long.
      case 'python' || 'python3':
        if (rest.firstOrNull != '-m') return words; // A script: unknown.
        rest = rest.sublist(1);
      case 'uv':
        if (rest.firstOrNull != 'run') return words;
        rest = _withoutFlags(rest.sublist(1));
      default:
        rest = _withoutFlags(rest);
    }
    words = _withoutValues(rest);
  }
  return words;
}

/// The parts of [command]; null when it has something to guess at.
List<List<String>>? _parts(String command) {
  if (command.contains(RegExp(r'\n|`|\$\('))) return null;
  final List<String> words;
  try {
    words = shellWords(command, signs: true);
  } on FormatException {
    return null;
  }
  final parts = [<String>[]];
  for (final word in words) {
    if (_separators.contains(word)) {
      parts.add([]);
    } else if (_redirect.hasMatch(word)) {
      parts.last.add('');
    } else if (_onlySigns.hasMatch(word)) {
      return null; // A subshell, a group, a job in the background.
    } else {
      parts.last.add(word);
    }
  }
  return parts;
}

Lane _laneOf(List<String> words, String? folder) {
  final name = words.isEmpty ? '' : nameOf(words.first);
  final isShell = _shells.contains(name);
  if (words case [_, '-c', final command] when isShell) {
    return classify(command, folder);
  }
  if (_install.hasMatch(words.join(' '))) return .free;
  final second = words.elementAtOrNull(1);
  if (isShell && folder != null && _lightScripts.contains(second)) {
    return .light;
  }
  final isLight = name == 'pre-commit'
      ? folder != null && hasLightHooks(folder)
      : _lightTools.contains(name);
  return isLight ? .light : .heavy;
}

/// The lane of [command] in [folder]: heavy unless each part of it is known.
Lane classify(String command, String? folder) {
  var at = folder;
  final found = <Lane>{};
  for (final part in _parts(command) ?? const <List<String>>[]) {
    final words = _peeled([
      for (final word in part)
        if (word.isNotEmpty) word,
    ]);
    if (words.firstOrNull == 'cd') {
      at = null;
    } else {
      found.add(_laneOf(words, at));
    }
  }
  if (found.isEmpty || found.contains(Lane.heavy)) return .heavy;
  return found.contains(Lane.light) ? .light : .free;
}

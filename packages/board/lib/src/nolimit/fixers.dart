/// The formatters and fixers that a repo itself names. Python:
/// `nolimit/fixes.py`.
///
/// One that finds errors it cannot fix is green: the gate reports those. Only
/// a crash is red.
library;

import 'package:board/src/files.dart';
import 'package:board/src/places.dart';
import 'package:python_compat/python_compat.dart';

final RegExp _checkFlags = pythonRegExp(
  r'(?:^|\s)(?:--check|-c|--list-different|-l)(?=\s|$)',
);

/// The fixers for [tree], as names and commands. eslint and prettier get the
/// paths that the scripts of its `package.json` give them, no others.
List<(String, String)> fixersOf(String tree) {
  final project = pythonReadText('$tree/pyproject.toml') ?? '';
  final run = isFile('$tree/uv.lock') ? 'uv run --frozen ' : '';
  final scripts = isFile('$tree/pnpm-lock.yaml')
      ? _scriptsOf(tree)
      : const <String>[];
  final lint = _wordsFor('eslint', scripts);
  final format = _wordsFor('prettier', scripts);
  return [
    if (project.contains('[tool.ruff') || isFile('$tree/ruff.toml'))
      (
        'fix-ruff',
        '${run}ruff check --fix-only --exit-zero --quiet . && '
            '${run}ruff format --quiet .',
      ),
    if (lint != null)
      // 1 is an error that it left, 2 a crash.
      ('fix-eslint', 'pnpm exec eslint --fix --quiet $lint ; test \$? -le 1'),
    if (format != null)
      (
        'fix-prettier',
        'pnpm exec prettier --write --log-level warn '
            '${pythonStrip(format.replaceAll(_checkFlags, ''))}',
      ),
  ];
}

List<String> _scriptsOf(String tree) =>
    switch (readJson('$tree/package.json')) {
      {'scripts': final Map<String, Object?> scripts} =>
        scripts.values.whereType<String>().toList(),
      _ => const [],
    };

/// What the first script that calls [tool] gives it; null when none does.
String? _wordsFor(String tool, List<String> scripts) {
  final call = pythonRegExp(
    r'(?:^|[;&|]\s*)(?:(?:pnpm exec|pnpm|npx)\s+)?'
    '$tool'
    r'\s+([^;&|]+)',
  );
  final hit = scripts.map(call.firstMatch).nonNulls.firstOrNull;
  return hit == null ? null : pythonStrip(hit.group(1)!);
}

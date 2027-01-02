/// Names what a tool call was.
///
/// The family is the group of a panel, as `git status`, `mcp:SERVER` or
/// `Read:memory`; the target is the one thing that it touched; the signature
/// is equal for two equal calls, so a loop shows.
library;

import 'dart:convert';

import 'package:crypto/crypto.dart';
import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/record.dart';

/// A longer target is cut.
const int kTargetChars = 160;

/// Words that only wrap the real command.
const Set<String> _wrappers = {
  'sudo', 'env', 'nice', 'ionice', 'timeout', 'time', 'nohup', 'exec', //
  'command', 'capped.sh', 'stdbuf', 'xargs',
};

/// Tools whose first argument says what the call did.
const Set<String> _withVerb = {
  'git', 'pnpm', 'npm', 'npx', 'flutter', 'dart', 'cargo', 'go', 'docker', //
  'systemctl', 'gh', 'pre-commit', 'uv', 'pip', 'yay', 'pacman', 'adb',
  'make', 'fvm', 'journalctl',
};
const Set<String> _takesValue = {'-C', '-c', '-n', '--dir', '--prefix'};
const Set<String> _shells = {'bash', 'sh', 'zsh'};
final RegExp _assign = RegExp('^[A-Za-z_][A-Za-z0-9_]*=');
final RegExp _segments = pythonRegExp(r'\s*(?:&&|\|\||;|\||\n)\s*');
final RegExp _numberish = pythonRegExp(r'^\d+[smhd]?$');
const List<(String, String)> _errors = [
  ('Exit code', 'exit_code'),
  ('<tool_use_error>', 'tool_error'),
  ("doesn't want to proceed", 'rejected'),
  ('Permission for this action was denied', 'denied'),
  ('hook error', 'hook'),
  ('TIME CAP', 'time_cap'),
  ('[Request interrupted', 'interrupted'),
];

List<String> _commandWords(List<String> words) => words
    .skipWhile(
      (word) =>
          _assign.hasMatch(word) ||
          _wrappers.contains(baseName(word)) ||
          word.startsWith('-') ||
          _numberish.hasMatch(word),
    )
    .toList();

String _firstArgument(Iterable<String> words) {
  var skip = false;
  for (final word in words) {
    if (skip) {
      skip = false;
    } else if (_takesValue.contains(word)) {
      skip = true;
    } else if (!const ['-', '<', '>', '2>'].any(word.startsWith)) {
      return word;
    }
  }
  return '';
}

String _nameOf(List<String> words) {
  final head = baseName(words.first);
  final rest = words.sublist(1);
  if (head.startsWith('python')) {
    final at = rest.indexOf('-m');
    if (at >= 0) {
      return at + 1 < rest.length ? '$head -m ${rest[at + 1]}' : '$head -m';
    }
    final script = _firstArgument(rest);
    return script.isEmpty ? head : '$head ${baseName(script)}';
  }
  final isShell = _shells.contains(head);
  if (isShell && rest.contains('-c')) return '$head -c';
  if (!isShell && !_withVerb.contains(head)) return head;
  final argument = _firstArgument(rest);
  return pythonStrip('$head ${isShell ? baseName(argument) : argument}');
}

/// The command that a shell call really ran, without wrappers and `cd`.
String bashFamily(String command) {
  var last = '';
  for (final segment in pythonStrip(command).split(_segments)) {
    final words = _commandWords(wordsOf(segment));
    if (words.isEmpty) continue;
    last = _nameOf(words);
    if (last != 'cd') return last;
  }
  return last.isEmpty ? '(empty)' : last;
}

String _pathKind(String path) {
  final name = baseName(path);
  if (name.startsWith('CLAUDE') && name.endsWith('.md')) return 'claude-md';
  final isClaude = path.contains('/.claude/');
  if (isClaude && (path.contains('/memory/') || path.contains('/memories/'))) {
    return 'memory';
  }
  if (path.contains('/.claude/rules') || path.contains('rules-ondemand')) {
    return 'rules';
  }
  if (path.contains('/skills/')) return 'skill';
  if (isClaude) return 'claude';
  return kImageSuffixes.any(path.toLowerCase().endsWith) ? 'image' : 'file';
}

String _text(Json input, String key) => switch (input[key]) {
  final String text => text,
  _ => '',
};

/// The group of a call of the tool [name].
String familyOf(String name, Json input) => switch (name) {
  'Bash' => bashFamily(_text(input, 'command')),
  _ when name.startsWith('mcp__') => 'mcp:${name.split('__')[1]}',
  'Skill' => 'skill',
  'Read' ||
  'Write' ||
  'Edit' ||
  'MultiEdit' ||
  'NotebookEdit' => '$name:${_pathKind(_text(input, 'file_path'))}',
  _ => name,
};

/// The one thing that a call of the tool [name] touched.
String targetOf(String name, Json input) {
  final String found;
  switch (name) {
    case 'Bash':
      found = _text(input, 'command');
    case _ when name.startsWith('mcp__'):
      found = name.split('__').skip(2).join('__');
    case 'Skill':
      found = _text(input, 'skill');
    case 'WebFetch':
      found = _hostOf(_text(input, 'url'));
    case 'WebSearch' || 'Grep' || 'Glob':
      final query = _text(input, 'query');
      found = query.isEmpty ? _text(input, 'pattern') : query;
    case 'Agent' || 'Task':
      final type = _text(input, 'subagent_type');
      final kind = type.isEmpty ? 'general-purpose' : type;
      found = _text(input, 'isolation') == 'worktree'
          ? '$kind [worktree]'
          : kind;
    case _:
      found = _text(input, 'file_path');
  }
  return firstOf(wordsOf(found).join(' '), kTargetChars);
}

final RegExp _url = RegExp('^(?:[A-Za-z][A-Za-z0-9+.-]*:)?//([^/?#]*)');

/// `urlsplit(url).netloc`.
String _hostOf(String url) =>
    _url.firstMatch(
      url
          .replaceFirst(RegExp(r'^[\x00-\x20]+'), '')
          .replaceAll(RegExp(r'[\t\r\n]'), ''),
    )?[1] ??
    '';

/// A short hash of the whole call.
String signatureOf(String name, Json input) => sha1
    .convert(utf8.encode(pythonJsonEncode([name, input], sortKeys: true)))
    .toString()
    .substring(0, 16);

/// Why a call failed, from the [text] of its result.
String errorKindOf(String text) {
  final head = firstOf(text, 400);
  for (final (needle, kind) in _errors) {
    if (head.contains(needle)) return kind;
  }
  return 'error';
}

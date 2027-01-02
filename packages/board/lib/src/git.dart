/// Git in the clone of a repo.
library;

import 'dart:io';

import 'package:board/src/process.dart';
import 'package:python_compat/python_compat.dart';

/// How long a git command may take.
const Duration kGitLimit = Duration(seconds: 50);
const int _tail = 600;

/// A git command that failed; the text ends with what git said.
class GitError implements Exception {
  /// It says [message].
  const new(this.message);

  /// What went wrong, and where.
  final String message;

  @override
  String toString() => message;
}

/// Runs git in [folder]. Throws a [GitError] when it took longer than [limit],
/// and when it failed unless [check] is off.
Future<Done> runGit(
  String folder,
  List<String> words, {
  Map<String, String>? env,
  bool check = true,
  Duration limit = kGitLimit,
}) async {
  final done = await capture(
    ['git', ...words],
    folder: folder,
    env: outsideVenv(env ?? Platform.environment)
      ..['GIT_TERMINAL_PROMPT'] = '0',
    limit: limit,
  );
  if (done == null) {
    throw GitError(
      'git ${words.join(' ')} timed out after ${limit.inSeconds} s '
      'in $folder',
    );
  }
  if (check && done.code != 0) {
    final said = [
      done.out,
      done.err,
    ].map(pythonStrip).where((part) => part.isNotEmpty).join('\n');
    throw GitError('git ${words.first} failed in $folder: ${_endOf(said)}');
  }
  return done;
}

String _endOf(String text) => text.length <= _tail
    ? text
    : String.fromCharCodes(text.runes.skip(text.runes.length - _tail));

/// Runs git in [folder] and returns its output; null when it failed or took
/// longer than [limit].
Future<String?> git(
  String folder,
  List<String> words, {
  Duration limit = kGitLimit,
}) async {
  try {
    return (await runGit(folder, words, limit: limit)).out;
  } on GitError {
    return null;
  } on ProcessException {
    return null;
  }
}

/// [env] without the Python environment of the server: a hook of another repo
/// must find its own Python.
Map<String, String> outsideVenv(Map<String, String> env) {
  final out = {...env};
  final venv = out.remove('VIRTUAL_ENV') ?? '';
  if (venv.isEmpty) return out;
  final path = (out['PATH'] ?? '').split(':');
  out['PATH'] = path
      .where((part) => part.replaceFirst(RegExp(r'/+$'), '') != '$venv/bin')
      .join(':');
  return out;
}

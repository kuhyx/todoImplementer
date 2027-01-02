/// Finds the commits of each session, from git and not from what a tool said.
///
/// Of 601 commit commands only 35 showed a hash (2026-10-17). So each command
/// is kept with its time and its repository. A commit whose hash a command
/// showed is of that command. Another one with the line `Co-Authored-By:
/// Claude` is of the nearest command whose time covers it. Rows are only
/// added, so a repository that is deleted later keeps its history.
library;

import 'dart:math';

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/git.dart';
import 'package:token_store/src/numbers.dart';

/// A commit may come this much before its command, in seconds.
const double kLead = 60;

/// And this much after its result: finish_auto.sh may run in the background.
const double kTail = 1800;

final RegExp _trailer = pythonRegExp(
  r'^Co-Authored-By:\s*Claude',
  ignoreCase: true,
  multiLine: true,
);

typedef _Command = ({
  String key,
  int prompt,
  double start,
  double end,
  String sha,
});

/// Gives each commit to its session; the number of new ones.
Future<int> discoverCommits(Database db) async {
  final tops = <String, String?>{};
  final byRepo = <String, List<_Command>>{};
  for (final row in db.select(
    'SELECT key, prompt_idx, ts, end_ts, sha, repo FROM commits',
  )) {
    final hint = row['repo'] as String? ?? '';
    if (!tops.containsKey(hint)) tops[hint] = await _topOf(hint);
    final top = tops[hint];
    if (top == null) continue;
    final start = row['ts'] as double;
    byRepo.putIfAbsent(top, () => []).add((
      key: row['key'] as String,
      prompt: row['prompt_idx'] as int,
      start: start,
      end: row['end_ts'] as double? ?? start,
      sha: row['sha'] as String? ?? '',
    ));
  }
  var added = 0;
  for (final MapEntry(key: repo, value: commands) in byRepo.entries) {
    final since = commands.map((c) => c.start).reduce(min) - kLead;
    for (final commit in await _log(repo, since)) {
      final command = _commandOf(commit, commands);
      if (command == null) continue;
      db.execute('INSERT OR IGNORE INTO session_commits VALUES (?,?,?,?,?)', [
        ...[commit.sha, repo, commit.ts, command.key, command.prompt],
      ]);
      added += db.updatedRows;
    }
  }
  return added;
}

Future<String?> _topOf(String hint) async {
  if (hint.isEmpty) return null;
  final out = await runGit(hint, ['rev-parse', '--show-toplevel']);
  final top = out?.trim() ?? '';
  return top.isEmpty ? null : top;
}

typedef _Commit = ({String sha, double ts, bool isClaude});

Future<List<_Commit>> _log(String repo, double since) async {
  final out = await runGit(repo, [
    ...['log', 'HEAD', '--since=@${since.truncate()}'],
    '--format=%H\x1f%ct\x1f%B\x1e',
  ]);
  return [
    for (final record in (out ?? '').split('\x1e'))
      if (record.trim().split('\x1f') case [
        final sha,
        final ts,
        final message,
        ...,
      ])
        (sha: sha, ts: double.parse(ts), isClaude: _trailer.hasMatch(message)),
  ];
}

_Command? _commandOf(_Commit commit, List<_Command> commands) {
  for (final command in commands) {
    if (command.sha.isNotEmpty && commit.sha.startsWith(command.sha)) {
      return command;
    }
  }
  if (!commit.isClaude) return null;
  final covering = commands.where(
    (command) =>
        command.start - kLead <= commit.ts &&
        commit.ts <= max(command.start, command.end) + kTail,
  );
  if (covering.isEmpty) return null;
  return minBy<_Command>(
    covering,
    (command) => (commit.ts - command.start).abs(),
  );
}

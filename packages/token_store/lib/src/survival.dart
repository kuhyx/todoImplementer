/// Whether a commit of a session survived. Git decides, never a model.
///
/// A commit is judged when it is [kWindowDays] old, at the last commit of
/// `HEAD` inside these days: `reverted` when another one says so, `churned`
/// when less than half of the lines it added are still its own (in its
/// [kMaxFiles] largest files), else `survived`. `pending` is younger;
/// `unknown` is gone, or not on `HEAD`, and does not count.
library;

import 'dart:io';

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/git.dart';

/// The days until a commit is judged.
const int kWindowDays = 14;

/// The same in seconds.
const int kWindow = kWindowDays * 86400;

/// The files of a commit whose lines are counted.
const int kMaxFiles = 10;

/// The verdicts that say how it ended.
const Set<String> kFinalVerdicts = {'survived', 'churned', 'reverted'};

/// How one commit ended, with the lines that it added and that are left.
typedef Verdict = ({String verdict, double ts, int added, int kept});

/// The rule.
String judge(int added, int kept, {required bool isReverted}) => isReverted
    ? 'reverted'
    : added > 0 && kept < 0.5 * added
    ? 'churned'
    : 'survived';

Future<List<(int, String)>> _added(String repo, String sha) async {
  final out = await runGit(repo, ['show', '--numstat', '--format=', sha]) ?? '';
  final rows = <(int, String)>[];
  for (final line in pythonSplitLines(out)) {
    final parts = line.split('\t');
    final count = int.tryParse(parts.first) ?? 0;
    if (parts.length >= 3 && count > 0) {
      rows.add((count, parts.skip(2).join('\t')));
    }
  }
  rows.sort(
    (a, b) => a.$1 != b.$1 ? b.$1 - a.$1 : compareByCodePoint(b.$2, a.$2),
  );
  return rows.take(kMaxFiles).toList();
}

Future<int> _kept(String repo, String at, String sha, String path) async {
  final out = await runGit(repo, ['blame', '--porcelain', at, '--', path]);
  return pythonSplitLines(out ?? '')
      .where((line) => line.startsWith('$sha '))
      .length;
}

/// Judges the commit [sha] of [repo] at the time [now].
Future<Verdict> evaluate(String repo, String sha, double now) async {
  Verdict none(String verdict, double ts) =>
      (verdict: verdict, ts: ts, added: 0, kept: 0);
  if (!Directory(repo).existsSync()) return none('unknown', 0);
  Future<String> line(List<String> args) async =>
      (await runGit(repo, args) ?? '').trim();
  final full = await line(['rev-parse', '--verify', '-q', '$sha^{commit}']);
  if (full.isEmpty) return none('unknown', 0);
  final shown = await line(['show', '-s', '--format=%ct', full]);
  final ts = double.tryParse(shown) ?? 0;
  if (now - ts < kWindow) return none('pending', ts);
  final onHead = await runGit(repo, [
    'merge-base', '--is-ancestor', full, 'HEAD', //
  ]);
  if (onHead == null) return none('unknown', ts);
  final until = '@${(ts + kWindow).truncate()}';
  final end = await line(['rev-list', '-1', '--before=$until', 'HEAD']);
  final log = await runGit(repo, [
    'log', '--format=%B', '--since=@${ts.truncate()}', '--until=$until', //
  ]);
  var added = 0;
  var kept = 0;
  for (final (count, path) in await _added(repo, full)) {
    added += count;
    kept += await _kept(repo, end.isEmpty ? full : end, full, path);
  }
  final isReverted = (log ?? '').contains('This reverts commit $full');
  return (
    verdict: judge(added, kept, isReverted: isReverted),
    ts: ts,
    added: added,
    kept: kept,
  );
}

/// Judges the commits without a last verdict until [isLate]; whether it came
/// to the end. A last verdict is never looked at again.
Future<bool> updateVerdicts(
  Database db,
  double now, {
  required bool Function() isLate,
}) async {
  final rows = db.select(
    'SELECT c.sha, c.repo, c.ts FROM session_commits c LEFT JOIN'
    ' commit_verdicts v ON v.sha = c.sha WHERE v.verdict IS NULL'
    " OR v.verdict = 'pending'",
  );
  for (final row in rows) {
    final ts = row['ts'] as double;
    if (now - ts < kWindow) continue;
    if (isLate()) return false;
    final repo = row['repo'] as String;
    final found = await evaluate(repo, row['sha'] as String, now);
    db.execute('INSERT OR REPLACE INTO commit_verdicts VALUES (?,?,?,?,?,?)', [
      ...[row['sha'], repo, if (found.ts == 0) ts else found.ts],
      ...[found.added, found.kept, found.verdict],
    ]);
  }
  return true;
}

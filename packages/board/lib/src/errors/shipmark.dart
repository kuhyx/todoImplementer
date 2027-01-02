/// Marks the errors of closed tickets as shipped.
library;

import 'package:board/src/errors/ledger.dart';
import 'package:board/src/errors/marks.dart';
import 'package:board/src/git.dart';
import 'package:board/src/repos.dart';
import 'package:board/src/text.dart';
import 'package:python_compat/python_compat.dart';

/// Gives the commit of a repo; empty when it has none here.
typedef HeadOf = Future<String> Function(String repo);

/// The commit of `origin/main` (or master) in the clone of [repo], after a
/// fetch. A slow network leaves the commit of the last fetch.
Future<String> originHead(Repos repos, String repo) async {
  final clone = repos.cloneOf(repo);
  if (clone == null) return '';
  Future<String?> commit(String ref) =>
      git(clone, ['rev-parse', '--verify', '--quiet', ref]);
  for (final branch in ['main', 'master']) {
    final ref = 'refs/remotes/origin/$branch';
    if (await commit(ref) == null) continue;
    await git(clone, [
      'fetch',
      '--quiet',
      'origin',
      branch,
    ], limit: const Duration(seconds: 30));
    return pythonStrip(await commit('$ref^{commit}') ?? '');
  }
  return '';
}

/// Marks each open error that [texts] name; says what became of each.
Future<Map<String, String>> markTexts(
  String root,
  Iterable<String> texts,
  double now,
  HeadOf head,
) async {
  final data = loadErrors(root);
  final outcome = <String, String>{};
  final open = <String, List<String>>{};
  for (final key in {...texts.expand(signatures)}) {
    final entry = data[key];
    if (entry == null) {
      outcome[key] = 'no ledger entry';
    } else if (entry['state'] != 'ticket') {
      outcome[key] = 'already ${pythonStrOf(entry['state'])}';
    } else {
      final repo = entry['repo'];
      final name = pythonTruthOf(repo) ? pythonStrOf(repo) : '';
      open.putIfAbsent(name, () => []).add(key);
    }
  }
  for (final MapEntry(key: repo, value: found) in open.entries) {
    final commit = repo.isEmpty ? '' : await head(repo);
    final ship = {
      for (final key in found)
        if (commit.isNotEmpty || needsNoCommit(key)) key,
    };
    if (ship.isNotEmpty) markShipped(root, ship, commit, now);
    final at = commit.isEmpty ? 'no commit' : cut(commit, 12);
    final where = repo.isEmpty ? 'no repo' : repo;
    for (final key in found) {
      outcome[key] = ship.contains(key)
          ? 'shipped at $at'
          : 'kept a ticket: $where has no checkout here, so no commit';
    }
  }
  return outcome;
}

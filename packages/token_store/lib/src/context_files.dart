/// The files that enter the context of Claude, and how large each one was.
///
/// The sizes come from the git history of `~/.claude`, from the last commit
/// seen on, and from `prune/DAY/sizes*.json`. The board reads the files
/// themselves when asked.
library;

import 'dart:io';

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/files.dart';
import 'package:token_store/src/git.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/places.dart';
import 'package:token_store/src/prices.dart';
import 'package:token_store/src/record.dart';
import 'package:token_store/src/schema.dart';
import 'package:token_store/src/store.dart';

/// Claude Code reads about this much of `MEMORY.md`.
const int kMemoryLimit = 24400;

/// Claude Code warns about a longer `CLAUDE.md`.
const int kClaudeMdLimit = 40000;

/// The longest description of a skill.
const int kDescriptionLimit = 1024;

const String _headKey = 'context_git_head';

/// A file and how it gets into the context: `always`, `in repo` or by its
/// `description`.
typedef ContextFile = ({String path, String kind, String standing, int? limit});

/// The `.md` files in [folder] and below, as Python sorts paths: by parts.
List<String> _below(String folder) {
  if (!Directory(folder).existsSync()) return const [];
  final paths = [
    for (final entry in Directory(
      folder,
    ).listSync(recursive: true, followLinks: false))
      if (entry.path.endsWith('.md')) entry.path,
  ];
  return paths..sort((a, b) {
    final (left, right) = (a.split('/'), b.split('/'));
    for (var at = 0; at < left.length && at < right.length; at++) {
      final order = compareByCodePoint(left[at], right[at]);
      if (order != 0) return order;
    }
    return left.length - right.length;
  });
}

/// The files that are there.
List<ContextFile> contextFiles(Places places) {
  final Places(:claude, :sources) = places;
  List<String> flat(String folder) => [
    for (final name in namesIn(folder))
      if (name.endsWith('.md')) '$folder/$name',
  ];
  List<String> each(String folder, String file) => [
    for (final name in namesIn(folder)) '$folder/$name/$file',
  ];
  final groups = <(List<String>, String, String, int?)>[
    (['$claude/CLAUDE.md'], 'global CLAUDE.md', 'always', kClaudeMdLimit),
    (flat('$claude/memories'), 'memories (@-imported)', 'always', null),
    (_below('$claude/rules'), 'rules (loaded recursively)', 'always', null),
    (
      each('$claude/skills', 'SKILL.md'),
      'skill',
      'description',
      kDescriptionLimit,
    ),
    (
      flat('$claude/agents'),
      'agent definition',
      'description',
      kDescriptionLimit,
    ),
    (flat('$claude/output-styles'), 'output style', 'always', null),
    (
      ['$claude/projects/-home-kuhy/memory/MEMORY.md'],
      'auto-memory index',
      'always',
      kMemoryLimit,
    ),
    for (final name in const ['CLAUDE.md', 'AGENTS.md'])
      (each(sources, name), 'repo $name', 'in repo', kClaudeMdLimit),
  ];
  return [
    for (final (paths, kind, standing, limit) in groups)
      for (final path in paths)
        if (File(path).existsSync())
          (path: path, kind: kind, standing: standing, limit: limit),
  ];
}

typedef _Change = ({String path, double ts, String blob});

/// The changes after the commit [since], and the newest commit.
Future<(List<_Change>, String)> _changes(String claude, String since) async {
  final head = (await runGit(claude, ['rev-parse', 'HEAD']) ?? '').trim();
  if (head.isEmpty || head == since) return (const <_Change>[], since);
  final log = await runGit(claude, [
    ...['log', '--raw', '--no-abbrev', '--format=@%ct'],
    if (since.isEmpty) 'HEAD' else '$since..HEAD',
  ]);
  final changes = <_Change>[];
  var ts = 0.0;
  for (final line in pythonSplitLines(log ?? '')) {
    if (line.startsWith('@')) {
      ts = double.parse(line.substring(1));
    } else if (line.startsWith(':') && line.endsWith('.md')) {
      final tab = line.indexOf('\t');
      changes.add((
        path: line.substring(tab + 1),
        ts: ts,
        blob: line.substring(0, tab).split(' ')[3],
      ));
    }
  }
  return (changes, head);
}

Future<Map<String, int>> _sizesOf(String claude, Set<String> blobs) async {
  if (blobs.isEmpty) return const {};
  final out = await runGit(claude, [
    'cat-file', '--batch-check', //
  ], input: '${blobs.join('\n')}\n');
  final sizes = <String, int>{};
  for (final line in pythonSplitLines(out ?? '')) {
    if (line.split(' ') case [final blob, _, final size]) {
      if (int.tryParse(size) case final bytes?) sizes[blob] = bytes;
    }
  }
  return sizes;
}

/// Lists the files again and adds the sizes that are new.
Future<void> refreshContextFiles(Database db, Places places) async {
  final claude = places.claude;
  db.execute('DELETE FROM context_files');
  insertAll(db, 'context_files', [
    for (final (:path, :kind, :standing, :limit) in contextFiles(places))
      [path, kind, standing, limit],
  ]);
  final (changes, head) = await _changes(claude, metaOf(db, _headKey) ?? '');
  final sizes = await _sizesOf(claude, {
    for (final change in changes)
      if (change.blob != '0' * 40) change.blob,
  });
  void add(Iterable<List<Object?>> rows) => insertAll(
    db,
    'context_sizes',
    rows,
    onConflict: 'ON CONFLICT DO NOTHING',
  );
  add([
    for (final (:path, :ts, :blob) in changes)
      ['$claude/$path', ts, sizes[blob] ?? 0, 'git'],
  ]);
  setMeta(db, _headKey, head);
  final prune = '$claude/token-report/prune';
  for (final day in namesIn(prune)) {
    for (final name in namesIn('$prune/$day')) {
      if (!name.startsWith('sizes') || !name.endsWith('.json')) continue;
      final path = '$prune/$day/$name';
      final bytes = objectOf(readObject(path)?['file_bytes']);
      if (bytes == null) continue;
      final stamp = changedAt(path);
      add([
        for (final MapEntry(:key, :value) in bytes.entries)
          if (value is int) ['$claude/$key', stamp, value, 'prune $day'],
      ]);
    }
  }
}

/// What a million tokens read from the cache cost over the last week, by the
/// calls of each model: a standing file costs its tokens, times the calls of a
/// day, times this.
void refreshCachePrice(Database db, PriceBook book, double now) {
  final rows = db.select(
    'SELECT model, COUNT(*) AS n FROM turns WHERE ts > ? GROUP BY model',
    [now - 7 * 86400],
  );
  final calls = rows.fold<int>(0, (sum, row) => sum + (row['n'] as int));
  final total = pythonSum([
    for (final row in rows)
      book.forModel(row['model'] as String).cacheRead * (row['n'] as int),
  ]);
  final price = calls == 0 ? 0.0 : total / calls;
  setMeta(db, 'cache_read_usd_per_mtok', pythonFloat(price));
}

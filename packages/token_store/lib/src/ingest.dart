/// One pass: reads the transcripts that changed, then every other source.
///
/// A pass that is out of time commits what it has; the next one goes on. So a
/// first read of months of transcripts is a few passes, and one that is killed
/// loses no more than [kBatchFiles] files.
library;

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/ab.dart';
import 'package:token_store/src/commits.dart';
import 'package:token_store/src/context_files.dart';
import 'package:token_store/src/efficiency.dart';
import 'package:token_store/src/files.dart';
import 'package:token_store/src/places.dart';
import 'package:token_store/src/pool.dart';
import 'package:token_store/src/prices.dart';
import 'package:token_store/src/rows.dart';
import 'package:token_store/src/schema.dart';
import 'package:token_store/src/sources.dart';
import 'package:token_store/src/store.dart';
import 'package:token_store/src/summary.dart';
import 'package:token_store/src/survival.dart';
import 'package:token_store/src/walk.dart';

/// The files of one commit.
const int kBatchFiles = 200;

/// From this many files on, other isolates read them.
const int kPoolFiles = 100;

/// What one pass did.
typedef Pass = ({int parsed, int refreshed, bool isComplete});

typedef _Changed = ({String path, FileStamp stamp});

Future<List<_Changed>> _changed(Database db, String root) async {
  final seen = {
    for (final row in db.select('SELECT path, size, mtime FROM files'))
      row['path'] as String: (
        size: row['size'] as int,
        changed: row['mtime'] as double,
      ),
  };
  final found = await findTranscripts(root);
  // Oldest first: history lands in order, and a live session is read last.
  return [
    for (final MapEntry(key: path, value: stamp) in found.entries)
      if (seen[path] != stamp) (path: path, stamp: stamp),
  ]..sort((a, b) {
    final order = a.stamp.changed.compareTo(b.stamp.changed);
    return order != 0 ? order : compareByCodePoint(a.path, b.path);
  });
}

/// Each file with what it holds, in order; null for one that is gone.
Stream<(_Changed, FileFacts?)> _read(
  List<_Changed> files,
  String root,
  PriceBook book,
) => mapAside(
  files,
  (file) => (file, walkFile(file.path, root, book)),
  pool: kPoolFiles,
);

/// Runs one pass of at most [budget] on the store in [places].
Future<Pass> ingest(Places places, PriceBook book, Duration budget) async {
  final clock = Stopwatch()..start();
  bool isLate() => clock.elapsed > budget;
  final db = openStore(places.store);
  try {
    final files = await _changed(db, places.root);
    final refreshed = <String>{};
    final waiting = <String>{};
    void settle() {
      for (final main in waiting.toList()..sort(compareByCodePoint)) {
        refreshSummary(db, main);
      }
      db.execute('COMMIT');
      refreshed.addAll(waiting);
      waiting.clear();
    }

    var parsed = 0;
    var gone = 0;
    db.execute('BEGIN');
    await for (final (file, facts) in _read(files, places.root, book)) {
      if (facts == null) {
        gone++;
        continue;
      }
      writeFacts(db, facts, file.path, file.stamp);
      waiting.add(facts.parent ?? facts.key);
      parsed++;
      if (parsed % kBatchFiles == 0) {
        settle();
        db.execute('BEGIN');
      }
      if (isLate()) break;
    }
    settle();
    final isRead = parsed + gone == files.length;
    return (
      parsed: parsed,
      refreshed: refreshed.length,
      isComplete: isRead && await _rest(db, places, book, isLate),
    );
  } finally {
    db.close();
  }
}

/// All that needs every transcript read; whether it came to the end.
Future<bool> _rest(
  Database db,
  Places places,
  PriceBook book,
  bool Function() isLate,
) => inTransaction(db, () async {
  readSources(db, places, book);
  await discoverCommits(db);
  final now = secondsOf(DateTime.now());
  final isJudged = await updateVerdicts(db, now, isLate: isLate);
  refreshEfficiency(db, now);
  refreshAb(db, '${places.claude}/logs');
  await refreshContextFiles(db, places);
  refreshCachePrice(db, book, now);
  setMeta(db, 'refreshed_at', pythonFloat(now));
  return isJudged;
});

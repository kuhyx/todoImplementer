/// What each request was answered with, by its id (guard 5).
///
/// A request that comes again gets its old answer and never runs twice. The
/// answers of writes also go to a file, before the result is written to the
/// database, so the next worker knows them. Those of reads stay in memory:
/// they change nothing, and a picture can be megabytes.
library;

import 'dart:convert';
import 'dart:io';

import 'package:board/board.dart';
import 'package:phone_relay/src/tree_diff.dart';
import 'package:rtdb_relay_dart/rtdb_relay_pc.dart';

/// How many reads it remembers.
const int kKeptReads = 1024;

/// How many writes it remembers; the file holds them all.
const int kKeptWrites = 50000;

/// Older rows leave the file when it is loaded.
const kKeepRows = Duration(days: 30);

final _beyondAscii = RegExp(r'[^\x00-\x7f]');

/// JSON without a character that a reader of lines could split at.
String _line(Json row) => jsonEncode(row).replaceAllMapped(
  _beyondAscii,
  (match) => '\\u${match[0]!.codeUnitAt(0).toRadixString(16).padLeft(4, '0')}',
);

/// The answers by the id of the request.
class DoneLog {
  /// Loads the rows of the file [path] and takes the old ones out of it.
  new(this.path, {DateTime? now, this.log = logToStderr}) {
    final file = File(path);
    if (!file.existsSync()) return;
    final first = (now ?? DateTime.now())
        .subtract(kKeepRows)
        .millisecondsSinceEpoch;
    final kept = StringBuffer();
    var bad = 0;
    for (final line in const LineSplitter().convert(file.readAsStringSync())) {
      switch (_decoded(line)) {
        case {
          'rid': final String rid,
          'at': final int at,
          'result': final Json result,
        }:
          if (at < first) continue;
          _keep(_writes, kKeptWrites, rid, result);
          kept.writeln(line);
        case _:
          bad++;
      }
    }
    if (bad > 0) log('WARNING', 'lines of the done-log skipped: $bad');
    writeText(path, '$kept');
  }

  static Object? _decoded(String line) {
    try {
      return jsonDecode(line);
    } on FormatException {
      return null;
    }
  }

  /// The file of the writes.
  final String path;

  /// Where a row that could not be stored is reported.
  final RelayLog log;

  final Map<String, Json> _reads = {};
  final Map<String, Json> _writes = {};

  /// The answer of the request [rid], or null.
  Json? operator [](String rid) => _writes[rid] ?? _reads[rid];

  /// Remembers the [result] of [rid]; [durable] also on the disk.
  void add(String rid, Json result, {required bool durable}) {
    if (!durable) return _keep(_reads, kKeptReads, rid, result);
    // First in memory: with a full disk the click still runs only once.
    _keep(_writes, kKeptWrites, rid, result);
    final at = DateTime.now().millisecondsSinceEpoch;
    try {
      appendLine(path, _line({'rid': rid, 'at': at, 'result': result}));
    } on FileSystemException catch (error) {
      log('ERROR', 'the done-log did not take $rid: $error');
    }
  }

  static void _keep(Map<String, Json> rows, int most, String rid, Json result) {
    rows
      ..remove(rid)
      ..[rid] = result;
    if (rows.length > most) rows.remove(rows.keys.first);
  }
}

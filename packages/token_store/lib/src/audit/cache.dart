/// What the audit read of a file, kept until the file changes.
/// Python: `tokens/audit/filecache.py`; both use the same files.
library;

import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/files.dart';

/// A file and its mark.
typedef MarkedFile = ({String path, FileMark mark});

const int _idleDays = 90;
const Map<String, int> _idleDaysOf = {'session': 14, 'session-cut': 14};

/// A folder for each kind, with a file for each path.
///
/// An entry that cannot be read or written counts as not there.
class AuditCache {
  /// The cache in [folder].
  const new(this.folder, {this.until});

  /// The one of the user with this [environment].
  factory of(Map<String, String> environment, {DateTime? until}) {
    String? named(String name) => switch (environment[name]) {
      null || '' => null,
      final value => value,
    };
    final board = named('TODOIMPL_HOME');
    if (board != null) {
      return AuditCache('$board/cache/audit', until: until);
    }
    final base = named('XDG_CACHE_HOME') ?? '${named('HOME') ?? ''}/.cache';
    return AuditCache('$base/todoimpl/audit', until: until);
  }

  /// Where.
  final String folder;

  /// When a run stops reading files. What it read is kept here, and the next
  /// run reads the rest.
  final DateTime? until;

  static final Converter<List<int>, Object?> _decoder = utf8.decoder.fuse(
    json.decoder,
  );

  File _entry(String kind, String path) =>
      File('$folder/$kind/${sha1.convert(utf8.encode(path))}.json');

  /// What was kept of [file]; null when it changed, or when [extra] is not
  /// what it was.
  Object? load(String kind, MarkedFile file, [String extra = '']) {
    final entry = _entry(kind, file.path);
    try {
      final stored = _decoder.convert(entry.readAsBytesSync());
      if (stored
          case {
            'path': final String path,
            'sig': [final int size, final int nanos],
            'extra': final String held,
            'data': final data,
          }
          when path == file.path &&
              (size: size, nanos: nanos) == file.mark &&
              held == extra) {
        entry.setLastModifiedSync(DateTime.now());
        return data;
      }
    } on FileSystemException {
      return null;
    } on FormatException {
      return null;
    }
    return null;
  }

  /// Keeps [data] for [file] as it is now.
  void store(String kind, MarkedFile file, Object? data, [String extra = '']) {
    final entry = _entry(kind, file.path);
    final text = pythonJsonEncode({
      'path': file.path,
      'sig': [file.mark.size, file.mark.nanos],
      'extra': extra,
      'data': data,
    }, compact: true);
    try {
      entry.parent.createSync(recursive: true);
      File('${entry.path}.$pid.tmp')
        ..writeAsStringSync(text)
        ..renameSync(entry.path);
    } on FileSystemException {
      return;
    }
  }

  /// Deletes the entries that nobody read for a long time; gives how many.
  int prune(DateTime now) {
    var gone = 0;
    for (final kind in namesIn(folder)) {
      final limit = Duration(days: _idleDaysOf[kind] ?? _idleDays);
      for (final name in namesIn('$folder/$kind')) {
        if (!name.endsWith('.json')) continue;
        final entry = File('$folder/$kind/$name');
        try {
          if (now.difference(entry.lastModifiedSync()) <= limit) continue;
          entry.deleteSync();
          gone++;
        } on FileSystemException {
          continue;
        }
      }
    }
    return gone;
  }
}

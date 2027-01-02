/// The files that are in the context of each call, and what they cost. Python:
/// `tokens_api/context.py`.
library;

import 'dart:convert';
import 'dart:io';

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/limits.dart';
import 'package:token_store/src/api/overview.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

/// The calls of so many days say how many there are in one.
const int _days = 7;

String? _read(String path) {
  try {
    final bytes = File(path).readAsBytesSync();
    return utf8
        .decode(bytes, allowMalformed: true)
        .replaceAll('\r\n', '\n')
        .replaceAll('\r', '\n');
  } on FileSystemException {
    return null;
  }
}

int _linesOf(String text) =>
    '\n'.allMatches(text).length +
    (text.isNotEmpty && !text.endsWith('\n') ? 1 : 0);

/// The bytes that are in the context before the file is opened.
int _standingBytes(String text, String standing) {
  if (standing != 'description') return utf8.encode(text).length;
  const name = 'description:';
  final head = firstOf(text, 4000);
  final at = head.indexOf(name);
  if (at < 0) return 0;
  return utf8
      .encode(head.substring(at + name.length).split('\n---').first)
      .length;
}

double _callsPerDay(Database db, Filters filters, [String repo = '']) {
  final count = db
      .select(
        'SELECT COUNT(*) FROM turns WHERE$kTurnsClause'
        " AND (? = '' OR cwd = ? OR cwd LIKE ? || '/%')",
        [
          filters.until - _days * 86400,
          filters.until,
          ...filters.rest,
          ...[repo, repo, repo],
        ],
      )
      .single
      .columnAt(0);
  return (count as int) / _days;
}

String _folderOf(String path) => path.substring(0, path.lastIndexOf('/'));

String? _warning(Json checked) {
  for (final one in (checked['breaches']! as List<Object?>).cast<Json>()) {
    if (one['hard'] == true) {
      return 'over ${withCommas(one['limit']! as num)} ${one['measure']}:'
          ' ${one['why']}';
    }
  }
  return null;
}

Json _file(
  Row row,
  Json config,
  double price,
  double Function(String repo) callsIn,
) {
  final path = row['path'] as String;
  final kind = row['kind'] as String;
  final standing = row['standing'] as String;
  final text = _read(path);
  final size = text == null ? null : utf8.encode(text).length;
  final standingBytes = text == null ? 0 : _standingBytes(text, standing);
  final lines = text == null ? null : _linesOf(text);
  final tokens = standingBytes ~/ kCharsPerToken;
  final checked = limitStatus(config, (
    name: baseName(path),
    kind: kind,
    standing: standing,
    sizes: {
      'lines': lines ?? 0,
      'bytes': size ?? 0,
      'standing_bytes': standingBytes,
      'tokens': tokens,
    },
  ));
  return {
    'path': path,
    'kind': kind,
    'standing': standing,
    'bytes': size,
    'lines': lines,
    'tokens': tokens,
    'usd_per_day':
        tokens *
        callsIn(standing == 'in repo' ? _folderOf(path) : '') *
        price /
        1e6,
    'warning': size == null ? null : _warning(checked),
    ...checked,
  };
}

/// The panel; [config] is the object in `context_limits.json`.
Json contextFiles(Database db, Filters filters, Json config) {
  final price = pythonFloatOf(metaOf(db, 'cache_read_usd_per_mtok')) ?? 0;
  final everywhere = _callsPerDay(db, filters);
  final history = <Object?, List<Json>>{};
  for (final row in db.select(
    'SELECT path, ts, bytes, source FROM context_sizes ORDER BY ts',
  )) {
    (history[row['path']] ??= []).add({...row}..remove('path'));
  }
  final calls = <String, double>{'': everywhere};
  double callsIn(String repo) =>
      calls[repo] ??= _callsPerDay(db, filters, repo);
  final files = [
    for (final row in db.select(
      'SELECT path, kind, standing FROM context_files',
    ))
      {
        ..._file(row, config, price, callsIn),
        'history': history[row['path']] ?? const <Json>[],
      },
  ];
  return {
    'files': sortedBy(
      files,
      (a, b) => (b['usd_per_day']! as num).compareTo(a['usd_per_day']! as num),
    ),
    'calls_per_day': everywhere,
    'price_per_mtok': price,
    'measure_command': config['measure_command'],
  };
}

/// The text of the listed file at [path] and its last commits; null for a path
/// that is not in the list.
Json? contextFile(Database db, String path) {
  final listed = db.select('SELECT kind FROM context_files WHERE path = ?', [
    path,
  ]).firstOrNull;
  if (listed == null) return null;
  var log = '';
  try {
    final out = Process.runSync('timeout', [
      ...['10', '/usr/bin/git', '-C', _folderOf(path), 'log', '-30'],
      ...['--format=%h %cs %s', '--', path],
    ], stdoutEncoding: const Utf8Codec(allowMalformed: true));
    log = '${out.stdout}';
  } on ProcessException {
    // No git: the text alone.
  }
  return {
    'path': path,
    'kind': listed.columnAt(0),
    'content': _read(path),
    'git_log': pythonSplitLines(log),
  };
}

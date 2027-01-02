/// The MCP servers and skills that nothing called, in two windows.
/// Python: `tokens/audit/unused.py`.
///
/// A week alone is no proof: one list of a week had six servers on it that
/// were used in the same month.
library;

import 'dart:convert';
import 'dart:io';

import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/audit/cache.dart';
import 'package:token_store/src/audit/surfaces.dart';
import 'package:token_store/src/files.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/places.dart';
import 'package:token_store/src/pool.dart';
import 'package:token_store/src/record.dart';

/// The days of the short window.
const int kShortDays = 7;

/// The days of the long one.
const int kLongDays = 30;

const int _day = 86400;
const int _pool = 200;
const String _serverCall = '"name":"mcp__([a-zA-Z0-9_-]+)__';
const String _skillCall = '"skill":"([^"]+)"';
const List<String> _patterns = [_serverCall, _skillCall];

/// How often one of them was called in each window.
typedef Usage = ({String name, int short, int long});

/// What nobody called in both windows: safe to park.
bool isDead(Usage usage) => usage.short == 0 && usage.long == 0;

/// The calls of each server and each skill.
typedef UsageTable = ({List<Usage> servers, List<Usage> skills});

// The pattern on the raw bytes: the files have gigabytes, and the names that it
// finds are few.
Json _count(MarkedFile file) {
  final String body;
  try {
    body = latin1.decode(File(file.path).readAsBytesSync());
  } on FileSystemException {
    return const {};
  }
  return {
    for (final pattern in _patterns) pattern: _named(body, RegExp(pattern)),
  };
}

Map<String, int> _named(String body, RegExp pattern) {
  final found = <String, int>{};
  for (final match in pattern.allMatches(body)) {
    found.count(utf8.decode(latin1.encode(match[1]!), allowMalformed: true));
  }
  return found;
}

Json _counted(MarkedFile file, AuditCache cache) {
  final extra = _patterns.join('\n');
  if (cache.load('calls', file, extra) case final Json held) return held;
  final found = _count(file);
  if (found.isNotEmpty) cache.store('calls', file, found, extra);
  return found;
}

/// How often the transcripts in [files] called what is registered in [places].
Future<UsageTable> usageOf(
  Places places,
  Map<String, FileMark> files,
  AuditCache cache,
  double now,
) async {
  final short = {for (final pattern in _patterns) pattern: <String, int>{}};
  final long = {for (final pattern in _patterns) pattern: <String, int>{}};
  double since(int days) => now - days * _day;
  final wanted = <MarkedFile>[
    for (final MapEntry(key: path, value: mark) in files.entries)
      if (changedOf(mark.nanos) >= since(kLongDays)) (path: path, mark: mark),
  ];
  // One line for the isolates: a closure takes all that it can see along.
  final counted = _countAll(wanted, cache);
  var at = 0;
  await for (final found in counted) {
    final isShort = changedOf(wanted[at++].mark.nanos) >= since(kShortDays);
    for (final pattern in _patterns) {
      for (final MapEntry(:key, :value)
          in (objectOf(found[pattern]) ?? const {}).entries) {
        long[pattern]!.count(key, value! as int);
        if (isShort) short[pattern]!.count(key, value as int);
      }
    }
  }
  List<Usage> of(List<String> names, String pattern) => [
    for (final name in names..sort(compareByCodePoint))
      (
        name: name,
        short: short[pattern]![name] ?? 0,
        long: long[pattern]![name] ?? 0,
      ),
  ];
  return (
    servers: of([...serverNames('${places.home}/.claude.json')], _serverCall),
    skills: of(skillNames(places), _skillCall),
  );
}

Stream<Json> _countAll(List<MarkedFile> files, AuditCache cache) => mapAside(
  files,
  (file) => _counted(file, cache),
  pool: _pool,
  until: cache.until,
);

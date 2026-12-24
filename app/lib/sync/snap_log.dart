/// Reads a published node by what changed since the version the phone holds
/// (`server/todoimpl/relay/snaplog.py`): 184 bytes for a board of 225 KB,
/// 1.6 KB for 2.7 MB of sessions (2026-12-24). A PC that keeps no log, or
/// one gone back to an older build, is read as before: the whole `snap/`.
library;

import 'package:rtdb_relay/rtdb_relay.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/diff_log.dart';
import 'package:todo_implementer/sync/gunzip.dart';
import 'package:todo_implementer/sync/layout.dart';

/// The version a held node is, kept inside it.
const kHeldRev = '_rev';

/// The nonce of that version: another log may use the same numbers.
const kHeldNonce = '_n';

/// Whole reads tried while the log moves on under them.
const _tries = 3;

/// The newest node [name], from [held] when the log still leads on from it;
/// null when the PC published none. [rev] is what `rev/<name>` says, when
/// known: a log behind it is one nobody writes any more.
Future<Json?> readNode(
  RtdbClient client,
  String name,
  Json? held, {
  int? rev,
  bool logs = kReadsLogs,
}) async {
  if (logs) {
    try {
      final next = await _fromLog(client, name, held);
      if (next != null && (intOr(next, kHeldRev) ?? 0) >= (rev ?? 0)) {
        return next;
      }
    } on Object catch (e) {
      // A damaged log is read around, or the page would stay as it is for
      // good. A dead network is not: `snap/` costs a thousand times more.
      if (e is! Error && e is! FormatException) rethrow;
    }
  }
  final node = await client.get(fullPath('snap/$name'));
  if (node is! Json) return null;
  return {...node, kHeldRev: ?rev};
}

Future<Json?> _fromLog(RtdbClient client, String name, Json? held) async {
  if (held != null) {
    final next = await _forward(client, name, held);
    if (next != null) return next;
  }
  for (var i = 0; i < _tries; i++) {
    final full = await client.get(fullPath('log/$name/full'));
    if (full is! Json) return null;
    final value = unpack(full);
    if (value is! Json) return null;
    final next = await _forward(client, name, _held(value, full));
    if (next != null) return next;
  }
  return null;
}

Json _held(Json value, Json entry) => {
  ...value,
  kHeldRev: entry['rev'],
  kHeldNonce: entry['n'],
};

/// [held] with every later change; null when the log does not lead on from
/// it: its entry left, is another log's, or a later one has no operation.
Future<Json?> _forward(RtdbClient client, String name, Json held) async {
  final rev = intOr(held, kHeldRev);
  final nonce = strOr(held, kHeldNonce);
  if (rev == null || nonce == null) return null;
  final node = await client.get(
    fullPath('log/$name/d'),
    query: keyRangeQuery('r${'$rev'.padLeft(12, '0')}'),
  );
  if (node is! Json) return null;
  final entries = [
    for (final key in node.keys.toList()..sort())
      if (node[key] case final Json entry) entry,
  ];
  if (entries.isEmpty || entries.first['n'] != nonce) return null;
  if (entries.length == 1) return held;
  Object? value = {...held}
    ..remove(kHeldRev)
    ..remove(kHeldNonce);
  var at = rev;
  for (final entry in entries.skip(1)) {
    if (entry.containsKey('f') || entry['rev'] != ++at) return null;
    value = applyOp(unpack(entry)! as Json, value);
  }
  return value is Json ? _held(value, entries.last) : null;
}

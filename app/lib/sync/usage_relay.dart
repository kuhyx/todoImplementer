/// The usage page's link to the PC: `tokens` read requests for the panels
/// and the sealed `snap/usage` node for the autonomy view
/// (DOCS-native-app-relay.md, "Kinds" and "Publishing").
library;

import 'dart:async';
import 'dart:convert';

import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/local_copy.dart';

/// What the usage page needs from the relay.
abstract interface class UsageRelay {
  /// The newest `snap/usage` (the `GET /api/usage` body), then every
  /// later one.
  Stream<Json> usage();

  /// `GET /api/tokens<path>?<query>` through the `tokens` read kind.
  Future<RelayOutcome> tokens(String path, String query);

  /// The last kept answer to the same [tokens] request, or null.
  Json? kept(String path, String query);

  /// The kept `snap/usage`, or null.
  Json? keptUsage();

  /// `snap/usage` read now.
  Future<RelayOutcome> freshUsage();
}

/// A kept answer over this many characters is cut to the first rows of each
/// table: the web build's localStorage holds about 5 MB.
const kKeptAnswerChars = 300000;

/// The rows such a cut table keeps.
const kKeptRows = 50;

/// Whether an answer is worth keeping: a tab's own, with no filter set.
bool _keeps(String path, String query) =>
    (path == '' || path == '/items' || path.startsWith('/panel/')) &&
    !query.contains('.limit=$kKeptRows') &&
    Uri(query: query).queryParameters.keys.every((k) => k.startsWith('t.'));

/// [data] cut to fit [kKeptAnswerChars], its `_tables` saying so.
Json _cut(Json data) {
  final tables = data['_tables'];
  if (tables is! Json || jsonEncode(data).length <= kKeptAnswerChars) {
    return data;
  }
  final out = {...data};
  final meta = {...tables};
  for (final MapEntry(key: id, value: m) in tables.entries) {
    final rows = data[id];
    if (m is Json && rows is List && rows.length > kKeptRows) {
      out[id] = rows.sublist(0, kKeptRows);
      meta[id] = {...m, 'shown': kKeptRows};
    }
  }
  return {...out, '_tables': meta};
}

/// Sends one request (production: `BoardRelay.send`).
typedef Send = Future<RelayOutcome> Function(String kind, Json body);

/// Reads one sealed node (production: `RtdbClient.get` of `snap/usage`).
typedef ReadNode = Future<Object?> Function();

/// [UsageRelay] over the board relay's request path and the `rev/usage`
/// change signal.
class RtdbUsageRelay implements UsageRelay {
  /// Creates the relay.
  /// If [local] is provided, the kept snapshot is emitted first (offline
  /// start), and every successful fetch is saved (storage errors swallowed).
  const new({
    required this.send,
    required this.read,
    required this.moves,
    this.local,
  });

  /// Request sender.
  final Send send;

  /// `snap/usage` reader.
  final ReadNode read;

  /// Emits when `rev/usage` moves.
  final Stream<int> Function() moves;

  /// Optional local copy for offline snapshots.
  final LocalCopy? local;

  Future<Json?> _fetch() async {
    final node = await read();
    return node is Json ? node : null;
  }

  Future<void> _save(Json node) async {
    final store = local;
    if (store == null) return;
    try {
      await store.saveSnapshot('usage', node);
    } on Object {
      // A full disk must not break the live answer.
    }
  }

  @override
  Stream<Json> usage() async* {
    final kept = local?.snapshot('usage');
    if (kept != null) {
      yield kept;
    }

    var last = kept;
    try {
      final first = await _fetch();
      if (first != null) {
        if (first != last) yield first;
        last = first;
        await _save(first);
      }
    } on Object {
      // Swallow fetch error; kept page (if any) stays and stream re-reads
      // on next moves event.
    }
    await for (final _ in moves()) {
      try {
        final next = await _fetch();
        if (next != null) {
          if (next != last) yield next;
          last = next;
          await _save(next);
        }
      } on Object {
        // Swallow fetch error; kept page (if any) stays and stream re-reads
        // on next moves event.
      }
    }
  }

  static String _name(String path, String query) => 'tokens:$path?$query';

  Future<void> _keep(String name, Json data) async {
    try {
      await local?.saveSnapshot(name, _cut(data));
    } on Object {
      // A full storage must not break the live answer.
    }
  }

  @override
  Future<RelayOutcome> tokens(String path, String query) async {
    final out = await send('tokens', {'path': path, 'query': query});
    if (out case RelayOk(:final data) when _keeps(path, query)) {
      unawaited(_keep(_name(path, query), data));
    }
    return out;
  }

  @override
  Json? kept(String path, String query) => local?.snapshot(_name(path, query));

  @override
  Json? keptUsage() => local?.snapshot('usage');

  @override
  Future<RelayOutcome> freshUsage() async {
    try {
      final node = await _fetch();
      if (node != null) {
        await _save(node);
        return RelayOk(node);
      }
    } on Object catch (e) {
      return RelayFailed(code: 'offline', error: '$e', retry: true);
    }
    return const RelayFailed(code: 'offline', error: 'no usage', retry: true);
  }
}

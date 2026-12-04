/// The usage page's link to the PC: `tokens` read requests for the panels
/// and the sealed `snap/usage` node for the autonomy view
/// (DOCS-native-app-relay.md, "Kinds" and "Publishing").
library;

import 'dart:async';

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

  @override
  Future<RelayOutcome> tokens(String path, String query) =>
      send('tokens', {'path': path, 'query': query});
}

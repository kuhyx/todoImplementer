/// The usage page's link to the PC: `tokens` read requests for the panels
/// and the sealed usage node for the autonomy view
/// (DOCS-native-app-relay.md, "Kinds", and DOCS-native-app-relay-publish.md).
library;

import 'dart:async';
import 'dart:convert';

import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/local_copy.dart';
import 'package:todo_implementer/sync/pace.dart';

/// What the usage page needs from the relay.
abstract interface class UsageRelay {
  /// The newest usage node (the `GET /api/usage` body), then every
  /// later one.
  Stream<Json> usage();

  /// `GET /api/tokens<path>?<query>` through the `tokens` read kind.
  Future<RelayOutcome> tokens(String path, String query);

  /// The last kept answer to the same [tokens] request, or null.
  Json? kept(String path, String query);

  /// The kept usage node, or null.
  Json? keptUsage();

  /// The usage node read now.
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

/// The least time between two reads of the usage node.
const kUsageGap = Duration(seconds: 3);

/// Sends one request (production: `BoardRelay.send`).
typedef Send = Future<RelayOutcome> Function(String kind, Json body);

/// Reads the usage node, at counter `rev` when the watcher reported one
/// (production: `SnapReader.read`, which keeps it on the device).
typedef ReadNode = Future<Json?> Function([int? rev]);

/// [UsageRelay] over the board relay's request path and the `rev/usage`
/// change signal.
class RtdbUsageRelay implements UsageRelay {
  /// Creates the relay.
  /// The node [last] had comes first (offline start); every answer of a tab
  /// is saved to [local] (storage errors swallowed).
  const new({
    required this.send,
    required this.read,
    required this.moves,
    this.last,
    this.local,
    this.gap = kUsageGap,
  });

  /// Request sender.
  final Send send;

  /// The usage node's reader.
  final ReadNode read;

  /// The usage node this device last had (production: `SnapReader.kept`).
  final Json? Function()? last;

  /// Emits when `rev/usage` moves.
  final Stream<int> Function() moves;

  /// The least time between two reads.
  final Duration gap;

  /// Optional local copy for the tabs' answers.
  final LocalCopy? local;

  @override
  Stream<Json> usage() async* {
    var shown = keptUsage();
    if (shown != null) yield shown;

    // A failed read leaves the page as it is until the next move.
    Future<Json?> next([int? rev]) async {
      try {
        final node = await read(rev);
        return node == null || identical(node, shown) ? null : shown = node;
      } on Object {
        return null; // `on Object`: transport Errors and Exceptions alike
      }
    }

    yield* Pace(gap).each(moves(), next);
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
  Json? keptUsage() => last?.call();

  @override
  Future<RelayOutcome> freshUsage() async {
    try {
      final node = await read();
      if (node != null) return RelayOk(node);
    } on Object catch (e) {
      return RelayFailed(code: 'offline', error: '$e', retry: true);
    }
    return const RelayFailed(code: 'offline', error: 'no usage', retry: true);
  }
}

/// The real [BoardRelay]: the board and the merges through a [SnapReader],
/// the `rev` counters as the change signal, and requests through the shared
/// `requests` listen (DOCS-native-app-relay.md, "Kinds", and
/// DOCS-native-app-relay-publish.md).
library;

import 'dart:async';

import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:rtdb_relay/rtdb_relay.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/http_calls.dart';
import 'package:todo_implementer/sync/layout.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/pace.dart';
import 'package:todo_implementer/sync/pack_codec.dart';
import 'package:todo_implementer/sync/send_tries.dart';
import 'package:todo_implementer/sync/snap_reader.dart';

/// Follows `requests/<rid>` (production: `RequestHub.watch`).
typedef RequestWatch = Stream<Object?> Function(String rid);

/// Emits when `rev/board` moves (production: `RevWatcher.changesOf`).
typedef BoardMoves = Stream<int> Function();

/// Emits when `rev/<key>` moves.
typedef RevMoves = Stream<int> Function(String key);

Stream<int> _still(String _) => const Stream.empty();

/// The app's one `rev` listen. Only a browser runs out of connections, so only
/// there it closes while a request runs: on the phone the board went unheard
/// for as long as requests kept coming (kuhy, 2026-12-25: "it says "done" byt
/// it is jn inprogress mode").
RevWatcher revWatcher(
  RtdbStream stream,
  RequestHub hub, {
  bool browser = kIsWeb,
}) =>
    RevWatcher(stream, fullPath('rev'), yieldTo: browser ? hub.inFlight : null);

/// The least time between two board reads (the PC page's own pace, T2692).
const kBoardGap = Duration(seconds: 3);

/// Board relay over Firebase RTDB.
class RtdbBoardRelay implements BoardRelay {
  /// Creates the relay for this install's device [dev].
  new({
    required this.client,
    required this.dev,
    required this.watch,
    required this.moves,
    RevMoves? revOf,
    SnapReader? snaps,
    DateTime Function()? clock,
    Duration gap = kBoardGap,
  }) : snaps = snaps ?? SnapReader(client),
       revOf = revOf ?? _still,
       _pace = Pace(gap),
       _clock = clock ?? DateTime.now;

  /// Wires the relay to one shared stream, as the app runs it.
  factory live({
    required RtdbClient client,
    required RtdbStream stream,
    required String dev,
  }) {
    final hub = RequestHub(stream, fullPath('requests'));
    final rev = revWatcher(stream, hub);
    return RtdbBoardRelay(
      client: client,
      dev: dev,
      watch: hub.watch,
      moves: () => rev.changesOf('board'),
      revOf: rev.changesOf,
    );
  }

  /// REST client (seals and opens).
  final RtdbClient client;

  /// The nodes' reader, shared with the other pages.
  final SnapReader snaps;

  /// This install's device id.
  final String dev;

  /// Request follower.
  final RequestWatch watch;

  /// Board change signal.
  final BoardMoves moves;

  /// Change signal of any `rev/<key>` (merges).
  final RevMoves revOf;

  final DateTime Function() _clock;

  final Pace _pace;

  Future<Board?> _fetch([int? rev]) async {
    final node = await snaps.read('board', known: rev);
    return node == null ? null : Board.fromJson(node);
  }

  @override
  Stream<Board> boards() async* {
    // First start: ask the worker to republish every node, then show what
    // is there now; later boards arrive with the `rev/board` moves.
    unawaited(LoadSteps.aside(() => send('snapshot_refresh', const {})));
    await for (final rev in _pace.reads(moves())) {
      final next = await _fetch(rev);
      if (next != null) yield next;
    }
  }

  @override
  Future<Board?> fresh() => _fetch();

  Future<List<MergeSuggestion>> _fetchMerges([int? rev]) async {
    final node = await snaps.read('merges', known: rev);
    return node == null ? const [] : mergesOf(node);
  }

  @override
  Stream<List<MergeSuggestion>> merges() async* {
    yield await _fetchMerges();
    await for (final rev in revOf('merges')) {
      yield await _fetchMerges(rev);
    }
  }

  @override
  Json? cachedDetail(String card) => null;

  @override
  Future<RelayOutcome> send(
    String kind,
    Json body, {
    Duration? timeout,
    String? rid,
  }) async {
    final now = _clock();
    rid ??= ulid(now: now);
    final result = Completer<Json>();
    final seen = Completer<void>(); // the request is in the database
    final track = LoadSteps.current?.track(Steps.phoneRequest);
    final sub = watch(rid).listen((node) {
      if (node is! Json) return;
      final r = objOr(node, 'result');
      if ((r ?? node['claim'] ?? node['req']) != null && !seen.isCompleted) {
        seen.complete();
      }
      if (r != null) {
        track?.done();
        if (!result.isCompleted) result.complete(r);
      } else if (node['claim'] != null) {
        track?.at(LoadStep.work);
      } else if (node['req'] != null) {
        track?.at(LoadStep.claim);
      }
    });
    Future<Object?> put() => client.put(fullPath('requests/$rid/req'), {
      'kind': kind,
      'dev': dev,
      'created': {'.sv': 'timestamp'},
      'sent_at': now.millisecondsSinceEpoch,
      'body': body,
      'z': 1, // a read's answer may come packed (`relay/packs.py`)
    });
    try {
      await (track == null ? put() : sendTries(put, track, seen: seen.future));
      track?.at(LoadStep.claim);
      final answer = timeout == null
          ? result.future
          : result.future.timeout(timeout);
      final got = await answer;
      final out = outcomeOf(switch (got['z']) {
        final String z => {...got, 'data': await unpacked(z)},
        _ => got,
      });
      // What a write changed shows with the very next move.
      if (callOf(kind, body)?.method == 'POST') _pace.hurry();
      return out;
    } on TimeoutException {
      return RelayFailed(
        code: 'timeout',
        error: 'no answer to $kind from the PC worker in $timeout',
        retry: true,
      );
    } on SendCancelled {
      return const RelayFailed(code: 'cancelled', error: 'cancelled');
    } on Object catch (error) {
      // `on Object`: transport Errors and Exceptions both reach the user.
      return RelayFailed(code: 'offline', error: '$error', retry: true);
    } finally {
      track?.done();
      await sub.cancel();
    }
  }
}

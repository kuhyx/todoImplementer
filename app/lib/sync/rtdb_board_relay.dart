/// The real [BoardRelay]: sealed REST reads of `snap/board`, the `rev`
/// counter as the change signal, and requests through the shared `requests`
/// listen (DOCS-native-app-relay.md, "Publishing" and "Kinds").
library;

import 'dart:async';

import 'package:rtdb_relay/rtdb_relay.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/http_calls.dart';
import 'package:todo_implementer/sync/layout.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/pace.dart';

/// Follows `requests/<rid>` (production: `RequestHub.watch`).
typedef RequestWatch = Stream<Object?> Function(String rid);

/// Emits when `rev/board` moves (production: `RevWatcher.changesOf`).
typedef BoardMoves = Stream<int> Function();

/// Emits when `rev/<key>` moves.
typedef RevMoves = Stream<int> Function(String key);

Stream<int> _still(String _) => const Stream.empty();

/// Reads and opens the node at [path], step by step for the wait around it.
Future<Object?> readNode(RtdbClient client, String path) async {
  final track = LoadSteps.current?.track(Steps.phoneRead);
  if (track == null) return await client.get(path);
  try {
    return await track.run(() => client.get(path));
  } finally {
    track.done();
  }
}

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
    DateTime Function()? clock,
    Duration gap = kBoardGap,
  }) : revOf = revOf ?? _still,
       _pace = Pace(gap),
       _clock = clock ?? DateTime.now;

  /// Wires the relay to one shared stream, as the app runs it.
  factory live({
    required RtdbClient client,
    required RtdbStream stream,
    required String dev,
  }) {
    final hub = RequestHub(stream, fullPath('requests'));
    final rev = RevWatcher(stream, fullPath('rev'), yieldTo: hub.inFlight);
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

  Future<Board?> _fetch() async {
    final node = await readNode(client, fullPath('snap/board'));
    return node is Json ? Board.fromJson(node) : null;
  }

  @override
  Stream<Board> boards() async* {
    // First start: ask the worker to republish every node, then show what
    // is there now; later boards arrive with the `rev/board` moves.
    unawaited(LoadSteps.aside(() => send('snapshot_refresh', const {})));
    await for (final _ in _pace.reads(moves())) {
      final next = await _fetch();
      if (next != null) yield next;
    }
  }

  Future<List<MergeSuggestion>> _fetchMerges() async {
    final node = await readNode(client, fullPath('snap/merges'));
    return node is Json ? mergesOf(node) : const [];
  }

  @override
  Stream<List<MergeSuggestion>> merges() async* {
    yield await _fetchMerges();
    await for (final _ in revOf('merges')) {
      yield await _fetchMerges();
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
    final track = LoadSteps.current?.track(Steps.phoneRequest);
    final sub = watch(rid).listen((node) {
      if (node is! Json) return;
      final r = objOr(node, 'result');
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
    });
    try {
      await (track == null ? put() : track.run(put));
      track?.at(LoadStep.claim);
      final answer = timeout == null
          ? result.future
          : result.future.timeout(timeout);
      final out = outcomeOf(await answer);
      // What a write changed shows with the very next move.
      if (callOf(kind, body)?.method == 'POST') _pace.hurry();
      return out;
    } on TimeoutException {
      return RelayFailed(
        code: 'timeout',
        error: 'no answer to $kind from the PC worker in $timeout',
        retry: true,
      );
    } on Object catch (error) {
      // `on Object`: transport Errors and Exceptions both reach the user.
      return RelayFailed(code: 'offline', error: '$error', retry: true);
    } finally {
      track?.done();
      await sub.cancel();
    }
  }
}

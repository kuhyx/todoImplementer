/// Offline-first around any [BoardRelay] (T2603): the kept board shows
/// before the first read and stays when the network drops (the live stream
/// reconnects with backoff), every board sync stores the details of the
/// cards that changed (one request at a time, a running card at most once
/// per [kPrefetchGap], so the PC worker and mobile data are spared), and
/// every `task_detail` answer is kept, so a drawer opens at once.
library;

import 'dart:async';
import 'dart:collection';

import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/local_copy.dart';
import 'package:todo_implementer/sync/outbox.dart';

/// How long one prefetch waits for the PC worker's answer.
const kPrefetchPatience = Duration(seconds: 15);

/// The least time between two prefetches of one card.
const kPrefetchGap = Duration(seconds: 60);

/// The first reconnect wait after the live board stream fails; it doubles
/// up to [kRetryMax] and resets with the next board.
const kRetryFirst = Duration(seconds: 2);

/// The longest reconnect wait.
const kRetryMax = Duration(seconds: 60);

/// [inner] plus the on-device [local] copy.
class OfflineRelay implements BoardRelay {
  /// Creates the relay; [retryAfter] is the first reconnect wait.
  new(
    this.inner,
    this.local, {
    this.retryAfter = kRetryFirst,
    this.restored,
    DateTime Function()? clock,
  }) : _clock = clock ?? DateTime.now,
       _outbox = Outbox(local);

  /// The live link to the PC.
  final BoardRelay inner;

  /// The kept board and details.
  final LocalCopy local;

  /// The first reconnect wait.
  final Duration retryAfter;

  /// Fires when the uninstall backup put unsent writes back into [local]
  /// (ac034412-0): the board shows them at once and, while the live board
  /// flows, sends them.
  final Stream<void>? restored;

  /// True while the live board stream is up (a restored queue is sent only
  /// then; otherwise on the next live board, as always).
  bool _live = false;

  /// Shows the kept board with the queue as it is now; null while nothing
  /// listens to [boards].
  void Function()? _reshow;

  final DateTime Function() _clock;

  /// Writes made offline, sent on the next sync (T2604).
  final Outbox _outbox;

  /// Each card's `updated` on the newest board.
  final _updated = <String, int?>{};

  /// When each card was last prefetched.
  final _fetchedAt = <String, DateTime>{};

  final _queue = Queue<String>();
  String? _inFlight;
  bool _draining = false;

  @override
  Stream<Board> boards() {
    // A controller, not async*: a cancelled `await for` generator waits for
    // the next live board, which may never come offline.
    StreamSubscription<Board>? sub;
    StreamSubscription<void>? back;
    Timer? retry;
    var wait = retryAfter;
    late final StreamController<Board> out;
    void connect() {
      // The real stream ends after an offline error; the kept board stays
      // on screen and the stream is opened again later.
      void again() {
        _live = false;
        retry = Timer(wait, connect);
        final doubled = wait * 2;
        wait = doubled > kRetryMax ? kRetryMax : doubled;
      }

      sub = inner.boards().listen(
        (board) {
          _live = true;
          wait = retryAfter;
          unawaited(_keep(() => local.saveBoard(board.raw)));
          _prefetch(board);
          out.add(_withQueued(board.raw) ?? board);
          // The bare relay: an offline resend must not queue itself again.
          unawaited(_outbox.drain(inner.send));
        },
        onError: (Object _) {},
        onDone: again,
      );
    }

    out = StreamController<Board>(
      onListen: () {
        if (local.board() case final kept?) {
          out.add(_withQueued(kept) ?? Board.fromJson(kept));
        }
        void reshow() {
          final kept = local.board();
          if (kept != null) out.add(_withQueued(kept) ?? Board.fromJson(kept));
        }

        _reshow = reshow;
        back = restored?.listen((_) {
          reshow();
          if (_live) unawaited(_outbox.drain(inner.send));
        });
        connect();
      },
      onCancel: () {
        _reshow = null;
        retry?.cancel();
        unawaited(back?.cancel());
        return sub?.cancel();
      },
    );
    return out.stream;
  }

  /// [raw] plus the queued new tasks, or null when none are queued.
  Board? _withQueued(Json raw) {
    final queued = _outbox.cards();
    if (queued.isEmpty) return null;
    return Board.fromJson({
      ...raw,
      'tasks': [...objs(raw, 'tasks'), ...queued],
    });
  }

  void _prefetch(Board board) {
    final now = _clock();
    for (final task in board.tasks) {
      _updated[task.id] = task.updated;
      final kept = local.stamp(task.id);
      final stale = task.updated == null
          ? local.detail(task.id) == null
          : kept != task.updated;
      final last = _fetchedAt[task.id];
      final recent = last != null && now.difference(last) < kPrefetchGap;
      final waiting = _queue.contains(task.id) || _inFlight == task.id;
      if (stale && !recent && !waiting) _queue.add(task.id);
    }
    unawaited(_drain());
  }

  Future<void> _drain() async {
    if (_draining) return;
    _draining = true;
    while (_queue.isNotEmpty) {
      final card = _inFlight = _queue.removeFirst();
      _fetchedAt[card] = _clock();
      await send('task_detail', {'card': card}, timeout: kPrefetchPatience);
    }
    _inFlight = null;
    _draining = false;
  }

  /// Runs one write to the kept copy; a full disk (the web build's
  /// localStorage quota) costs the copy, never the live answer.
  static Future<void> _keep(Future<void> Function() write) async {
    try {
      await write();
    } on Object {
      // `on Object`: platform storage throws Errors as well as Exceptions.
    }
  }

  @override
  Json? cachedDetail(String card) => local.detail(card);

  /// The writes still waiting in the outbox, in send order (the session
  /// sheet's unsent prompts).
  List<Json> queued() => local.outbox();

  @override
  Future<RelayOutcome> send(
    String kind,
    Json body, {
    Duration? timeout,
    String? rid,
  }) async {
    // The stamp as sent: a card that moves meanwhile is fetched again.
    final card = str(body, 'card');
    final stamp = _updated[card];
    // A write that may be queued keeps its first request id, so its resend
    // is the same request and the worker never runs it twice.
    final id = rid ?? (kOutboxKinds.contains(kind) ? ulid() : null);
    final out = await inner.send(kind, body, timeout: timeout, rid: id);
    if (Outbox.takes(kind, out)) {
      return await _keepOffline(kind, body, out, id);
    }
    if (kind == 'task_detail' && out is RelayOk) {
      await _keep(() => local.saveDetail(card, out.data, stamp: stamp));
    }
    return out;
  }

  /// Keeps an offline write; a full disk returns the [failed] outcome so
  /// the sheet keeps the text and shows the refusal.
  Future<RelayOutcome> _keepOffline(
    String kind,
    Json body,
    RelayOutcome failed,
    String? id,
  ) async {
    try {
      await _outbox.add(kind, body, id);
    } on Object {
      return failed;
    }
    // The unsent card shows now, not on the next live board (offline there
    // may be none until the app is opened again).
    if (kind == 'new_task') _reshow?.call();
    return const RelayOk({'queued': true});
  }

  @override
  Stream<List<MergeSuggestion>> merges() => inner.merges();

  @override
  Stream<List<Json>> liveFeed(String card) => inner.liveFeed(card);
}

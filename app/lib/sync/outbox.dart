/// Writes made with no network (T2604): a `new_task`, `task_send`,
/// `session_send` or `session_new` whose relay PUT never reached the RTDB
/// is kept on disk, shown as unsent (a Backlog card with the unsent glyph
/// for new tasks, an unsent prompt in the session sheet), and sent in order
/// on the next board sync with the request id of its first try, so it is
/// delivered once. A `timeout` is never queued: its request did land and the
/// worker serves it later, so a resend would make it twice.
library;

import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/local_copy.dart';

/// The request kinds that carry kuhy's own words, or his change of a note, and
/// are kept offline.
const kOutboxKinds = {
  'new_task',
  'task_send',
  'session_send',
  'session_new',
  'note_set',
};

/// The queue of unsent writes in [local].
class Outbox {
  /// Creates the outbox.
  new(this.local);

  /// Where the queue is kept.
  final LocalCopy local;

  bool _draining = false;

  /// Whether a [kind] request that ended in [out] belongs in the outbox.
  static bool takes(String kind, RelayOutcome out) =>
      kOutboxKinds.contains(kind) &&
      out is RelayFailed &&
      out.code == 'offline';

  /// Queues one request under its request id [id] (a new one when null):
  /// every resend carries it, so the worker answers a repeat from its
  /// done-log instead of running it again.
  Future<void> add(String kind, Json body, [String? id]) => local.saveOutbox([
    ...local.outbox(),
    {'kind': kind, 'body': body, 'id': id ?? ulid()},
  ]);

  /// The queued new tasks as Backlog cards (`status: unsent`, no actions).
  List<Json> cards() => [
    for (final (i, q) in local.outbox().indexed)
      if (q['kind'] == 'new_task')
        if (objOr(objOr(q, 'body') ?? const {}, 'args') case final args?)
          {
            'id': 'queued-$i',
            'title': str(args, 'title'),
            'repo': strOr(args, 'repo'),
            'repos': strs(args, 'repos'),
            'column': 'backlog',
            'status': 'unsent',
            'priority': 'normal',
            'actions': const <Json>[],
          },
  ];

  /// Sends the queue in order through [send] until one is still offline.
  /// A refusal drops the request: resending would be refused again. An
  /// entry kept before ids existed, or restored with an id that is no ULID,
  /// gets one, written back before it is sent, so a kill mid-send still
  /// resends the same request. The worker never claims a request whose id is
  /// no ULID, so such a head would wait unanswered for good, and the `rev`
  /// listen, closed while a request is in flight, with it: no list moved.
  Future<void> drain(
    Future<RelayOutcome> Function(String kind, Json body, {String? rid}) send,
  ) async {
    if (_draining) return;
    _draining = true;
    try {
      for (
        var head = local.outbox().firstOrNull;
        head != null;
        head = local.outbox().firstOrNull
      ) {
        var id = strOr(head, 'id');
        if (id == null || !isUlid(id)) {
          id = ulid();
          final rest = local.outbox().skip(1);
          await local.saveOutbox([
            {...head, 'id': id},
            ...rest,
          ]);
        }
        final out = await send(
          str(head, 'kind'),
          objOr(head, 'body') ?? {},
          rid: id,
        );
        if (out is RelayFailed && out.code == 'offline') return;
        await local.saveOutbox(local.outbox().skip(1).toList());
      }
    } finally {
      _draining = false;
    }
  }
}

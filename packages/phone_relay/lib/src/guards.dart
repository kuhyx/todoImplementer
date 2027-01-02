/// The guards around each handler, before it runs: the schema, the size, the
/// age, the rate of the writes and the lanes.
library;

import 'dart:async';
import 'dart:collection';
import 'dart:convert';

import 'package:phone_relay/src/done_log.dart';
import 'package:phone_relay/src/envelope.dart';
import 'package:phone_relay/src/kinds.dart';
import 'package:phone_relay/src/packs.dart';
import 'package:phone_relay/src/tree_diff.dart';
import 'package:rtdb_relay_dart/rtdb_relay_pc.dart';

/// Answers one request that passed the guards; it gets all of it.
typedef RelayHandler = Future<Json> Function(Json request);

/// The most writes in one minute.
const kWritesPerMinute = 30;

const _reads = 4; // At the same time.
const _kilo = 1024;
const int _most = 256 * _kilo;
const int _mostWithFiles = 40 * _kilo * _kilo;
const _withFiles = {
  'new_task',
  'task_send',
  'image_upload',
  'session_send',
  'session_new',
};
const _oldest = Duration(days: 1);
const _slow = 5000; // In ms: longer on its way to the database is logged.

/// Lets so many run at once; the others wait in their order.
class _Gate {
  new(this._free);

  int _free;
  final Queue<Completer<void>> _waiting = Queue();

  Future<T> run<T>(Future<T> Function() work) async {
    if (_free > 0) {
      _free--;
    } else {
      final turn = Completer<void>();
      _waiting.add(turn);
      await turn.future;
    }
    try {
      return await work();
    } finally {
      // The next one takes this place over.
      _waiting.isEmpty ? _free++ : _waiting.removeFirst().complete();
    }
  }
}

/// Stops what must not run, and remembers what ran.
class Guards {
  /// Remembers in [done].
  new(this.done, {this.log = logToStderr, DateTime Function()? clock})
    : _clock = clock ?? DateTime.now;

  /// The answers so far.
  final DoneLog done;

  /// Where a slow request is reported.
  final RelayLog log;

  final DateTime Function() _clock;
  final _Gate _act = .new(1);
  final _Gate _read = .new(_reads);
  final Queue<DateTime> _writes = Queue();
  final Set<String> _packed = {};
  String? _acts;
  int _reading = 0;

  /// What runs now, for the beat of the worker.
  Json get lanes => {'act': _acts, 'read': _reading};

  /// What the library gives the handler of the request [rid].
  Json bodyFor(String rid, Json request) {
    final whole = normalized(request);
    if (whole['z'] == 1) _packed.add(rid);
    return {'rid': rid, 'request': whole};
  }

  /// [handler] of [kind] behind the guards.
  RequestHandler around(String kind, RelayHandler handler) => (body) async {
    final rid = body['rid']! as String;
    if (done[rid] != null) return const {}; // See [resultFor].
    final request = body['request']! as Json;
    _check(kind, request);
    if (laneOf(kind) == .act) {
      return await _act.run(() async {
        _acts = rid;
        try {
          return await handler(request);
        } finally {
          _acts = null;
        }
      });
    }
    return await _read.run(() async {
      _reading++;
      try {
        return await handler(request);
      } finally {
        _reading--;
      }
    });
  };

  void _check(String kind, Json request) {
    final most = _withFiles.contains(kind) ? _mostWithFiles : _most;
    if (jsonEncode(request).length > most) {
      throw RequestError('bad_request', 'request over ${most ~/ _kilo} KB');
    }
    if (problemOf(request) case final why?) {
      throw RequestError('bad_request', why);
    }
    final now = _clock();
    final sent = request['sent_at']! as int;
    if (now.millisecondsSinceEpoch - sent > _oldest.inMilliseconds) {
      throw const RequestError('expired', 'request is older than 24 h');
    }
    if (laneOf(kind) == .act) _countWrite(now);
    // By the clock of the database against the one of the phone.
    final took = (request['created'] as int? ?? 0) - sent;
    if (took > _slow) {
      log('WARNING', '$kind took $took ms from the phone to the database');
    }
  }

  void _countWrite(DateTime now) {
    const minute = Duration(minutes: 1);
    while (_writes.isNotEmpty && now.difference(_writes.first) >= minute) {
      _writes.removeFirst();
    }
    if (_writes.length >= kWritesPerMinute) {
      throw const RequestError(
        'rate_limited',
        'over 30 write requests in a minute',
        retry: true,
      );
    }
    _writes.add(now);
  }

  /// What is written for [rid]: its first answer when there is one. Else the
  /// new [result], which is remembered first.
  Json resultFor(String rid, Json result) {
    final takesPacked = _packed.remove(rid);
    if (done[rid] case final before?) return before;
    final lane = laneOf('${result['kind']}');
    final answer = takesPacked && lane == .read ? answerOf(result) : result;
    done.add(rid, answer, durable: lane == .act);
    return answer;
  }
}

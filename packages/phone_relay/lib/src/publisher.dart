/// The nodes `board`, `usage`, `sessions` and `merges`: each is the answer of
/// its GET, sealed, with its rev in the same write.
///
/// A node is written only when its content changed. While a phone looks, all
/// are read often; else only the board, which the pings come from: the app
/// asks for all of them when it starts ([Publisher.refreshAll]).
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:phone_relay/src/board_server.dart';
import 'package:phone_relay/src/packs.dart';
import 'package:phone_relay/src/signals.dart';
import 'package:phone_relay/src/stop.dart';
import 'package:phone_relay/src/tree_diff.dart';
import 'package:rtdb_relay_dart/rtdb_relay_pc.dart';

/// What the tree says of itself.
const Json treeMeta = {'min_client': 1, 'schema': 1};

/// The nodes.
const kNodes = ['board', 'usage', 'sessions', 'merges'];

/// Seconds between two reads of a node while a phone looks.
const kIntervals = {'board': 1, 'usage': 10, 'sessions': 5, 'merges': 10};

/// The same with no phone.
const kIdle = {'board': 4, 'usage': 600, 'sessions': 600, 'merges': 600};

const _watched = Duration(minutes: 10); // Looks so long after a request.
const _tick = Duration(milliseconds: 250);
const _stuckAfter = Duration(minutes: 1);

// These differ in each build of the same answer.
final _volatile = RegExp(r'"(?:generated_at|scan_ms|scanned)":[-+.\deE]+');

/// Reads a node; the status is 304 when [tag] still names its content.
typedef Source = Future<Answer> Function(String? tag);

/// Gets the old board (null at the first one) and the new one.
typedef OnBoard = void Function(Json? old, Json now);

String _tagOf(Answer answer) {
  if (answer.tag case final tag?) return tag;
  final text = utf8.decode(answer.body, allowMalformed: true);
  return '${sha256.convert(utf8.encode(text.replaceAll(_volatile, '')))}';
}

/// Keeps the nodes equal to what the board answers.
class Publisher {
  /// Publishes what [sources] read, by node, with [_db].
  new(
    this._db,
    this.sources, {
    required this.signals,
    this.onBoard,
    this.log = logToStderr,
    DateTime Function()? clock,
  }) : _clock = clock ?? DateTime.now;

  final RtdbClient _db;

  /// By node, in the order of the reads.
  final Map<String, Source> sources;

  /// The banners of the board.
  final Signals signals;

  /// Runs after each write of the board.
  final OnBoard? onBoard;

  /// Where a node that cannot be read is reported.
  final RelayLog log;

  final DateTime Function() _clock;

  /// The counter of each node.
  final Map<String, int> rev = {for (final name in kNodes) name: 0};

  final Map<String, Packs> _packs = {
    for (final name in kNodes) name: .new(name),
  };
  final Map<String, String> _tags = {};
  final Map<String, DateTime> _failing = {};
  final Map<String, Future<bool>> _running = {};
  Json? _board;
  DateTime? _touched;

  /// A phone asked for something: it looks.
  void touch() => _touched = _clock();

  /// Carries on from the tree: a restart never moves a counter back.
  Future<void> start() async {
    final root = _db.layout.root;
    if (await _db.get('$root/rev') case final Json now) {
      for (final name in kNodes) {
        if (now[name] case final int value when value > 0) rev[name] = value;
      }
    }
    for (final name in sources.keys) {
      _packs[name] = await Packs(name).load(_db, rev[name]!);
    }
    await _db.put('$root/meta', treeMeta);
  }

  /// Writes node [name] when it changed, and tells whether it did. A second
  /// call waits for the one that runs and then reads anew.
  Future<bool> publish(String name) {
    final before = _running[name];
    final next = before == null
        ? _publish(name)
        : before
              .then((_) {}, onError: (Object _) {})
              .then((_) => _publish(name));
    _running[name] = next;
    return next.whenComplete(() {
      if (_running[name] == next) unawaited(_running.remove(name));
    });
  }

  Future<bool> _publish(String name) async {
    final String tag;
    final Json value;
    try {
      final answer = await sources[name]!(_tags[name]);
      final isSameAsked = answer.status == HttpStatus.notModified;
      if (isSameAsked || _tags[name] == _tagOf(answer)) {
        _reads(name);
        return false;
      }
      value = dataOf(answer, limit: kLargestNode);
      tag = _tagOf(answer);
    } on Exception catch (error) {
      final why = error is RequestError ? error.message : '$error';
      log('WARNING', 'cannot read $name: $why');
      _stuck(name, why);
      return false;
    }
    _reads(name);
    final next = rev[name]! + 1;
    final step = _packs[name]!.step(value, next);
    if (step != null) {
      // One PATCH: a phone never sees a rev whose nodes are not there yet.
      await _db.patch(_db.layout.root, {...step.writes, 'rev/$name': next});
      rev[name] = next;
      _packs[name] = step.after;
    }
    _tags[name] = tag;
    // After a restart the pinger gets its first board, changed or not.
    if (name == 'board' && (step != null || _board == null)) {
      final old = _board;
      _board = value;
      onBoard?.call(old, value);
    }
    return step != null;
  }

  /// A phone shows no error for a node that stays old, so the board does.
  void _stuck(String name, String why) {
    final since = _failing.putIfAbsent(name, _clock);
    if (_clock().difference(since) >= _stuckAfter) {
      signals.fail(.stuck, '$name: $why');
    }
  }

  void _reads(String name) {
    _failing.remove(name);
    if (_failing.isEmpty) signals.ok(.stuck);
  }

  /// Reads every node now and writes what changed.
  Future<void> refreshAll() async {
    for (final name in sources.keys) {
      await publish(name);
    }
  }

  /// Reads each node on its interval until [stop]; the first round reads all.
  Future<void> run(Stop stop) async {
    final read = <String, DateTime>{};
    while (!stop.isOver) {
      final now = _clock();
      final touched = _touched;
      final isWatched = touched != null && now.difference(touched) < _watched;
      final every = isWatched ? kIntervals : kIdle;
      for (final name in sources.keys) {
        final last = read[name];
        final wait = Duration(seconds: every[name] ?? 1);
        if (last != null && now.difference(last) < wait) continue;
        await publish(name);
        read[name] = now;
      }
      await stop.pause(_tick);
    }
  }
}

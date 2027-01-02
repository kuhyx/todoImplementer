/// Pings the phone when the board has news
/// (`DOCS-native-app-relay-wake.md`, "Notifications").
///
/// A card that newly asks him, is finished or failed raises one ping. It
/// counts once it waited for [kSettle]: a session that rests a moment and goes
/// on is no news. One that stops waiting takes itself back with a quiet ping.
library;

import 'dart:async';

import 'package:phone_relay/src/marks.dart';
import 'package:phone_relay/src/night.dart';
import 'package:phone_relay/src/signals.dart';
import 'package:phone_relay/src/stop.dart';
import 'package:phone_relay/src/tree_diff.dart';
import 'package:phone_relay/src/wake.dart';
import 'package:rtdb_relay_dart/rtdb_relay_pc.dart';

/// Changes this close share one ping.
const kCoalesce = Duration(seconds: 2);

/// Of 190 sessions that went on over 10 s later, 31 did so within 20 s.
const kSettle = Duration(seconds: 20);

final _device = RegExp(r'^[A-Za-z0-9_-]{1,64}$');

/// Whether a phone that says [client] of itself wants pings.
bool wantsPings(Object? client) => client is Json && client['notify'] == true;

/// Compares the boards and tells the phone.
class Pinger {
  /// Pings with [waker] while a phone in [_db] wants it, until [stop].
  new(
    this._db,
    this.waker, {
    required this.signals,
    required this.stop,
    required this.night,
    this.log = logToStderr,
    this.coalesce = kCoalesce,
    DateTime Function()? clock,
  }) : _clock = clock ?? DateTime.now;

  final RtdbClient _db;

  /// Sends the pings.
  final Waker waker;

  /// The banners of the board.
  final Signals signals;

  /// Ends the wait for the next ping.
  final Stop stop;

  /// No ping goes out in it.
  final Night night;

  /// Where a ping that failed is reported.
  final RelayLog log;

  /// Between two looks whether there is news.
  final Duration coalesce;

  final DateTime Function() _clock;
  Marks _now = {};
  Marks? _told; // The first board counts as told.
  Map<(String, String), DateTime> _since = {};
  Future<void>? _pending;

  /// Ends when all that waits is told.
  Future<void> get idle => _pending ?? Future.value();

  /// Notes what waits on the board [now], which was [old] before.
  void onBoard(Json? old, Json now) {
    final told = _told ??= marked(old ?? now);
    final at = _clock();
    _now = marked(now);
    _since = {
      for (final MapEntry(key: card, value: marks) in _now.entries)
        for (final mark in marks) (card, mark): _since[(card, mark)] ?? at,
    };
    if (!isSameMarks(_now, told)) _pending ??= _tellAll();
  }

  Future<void> _tellAll() async {
    while (!stop.isOver && !isSameMarks(_now, _told!)) {
      await stop.pause(coalesce);
      // What changes at night makes one ping in the morning.
      final asleep = night.left(_clock());
      if (asleep > Duration.zero) await stop.pause(asleep);
      if (stop.isOver) break;
      try {
        await _tell();
      } on Object catch (error) {
        // A ping must never end the publisher.
        _failed(error);
      }
    }
    _pending = null;
  }

  void _failed(Object error) {
    signals.fail(.notify, describeError(error));
    log('WARNING', 'the ping failed: ${describeError(error)}');
  }

  /// Marks that the phone knows, and new ones that held for [kSettle].
  Marks _settled(Marks told) {
    final now = _clock();
    bool holds(String card, String mark) =>
        (told[card]?.contains(mark) ?? false) ||
        now.difference(_since[(card, mark)]!) >= kSettle;
    return {
      for (final MapEntry(key: card, value: marks) in _now.entries)
        if (marks.where((mark) => holds(card, mark)).toSet() case final found
            when found.isNotEmpty)
          card: found,
    };
  }

  Future<void> _tell() async {
    final told = _told!;
    final settled = _settled(told);
    if (isSameMarks(settled, told)) return;
    _told = settled;
    await _broadcast(quiet: !adds(told, settled));
  }

  Future<void> _broadcast({required bool quiet}) async {
    final clients = await _db.get('${_db.layout.root}/presence/clients');
    if (clients is! Json || !clients.values.any(wantsPings)) return;
    await waker.send(pingOf(_told!, _clock()), quiet: quiet);
    signals.ok(.notify);
  }

  /// Answers `notify_test` of the phone [device]: one ping with the counts of
  /// now, if it wants pings.
  Future<Json> test(String device) async {
    final client = _device.hasMatch(device)
        ? await _db.get('${_db.layout.root}/presence/clients/$device')
        : null;
    if (!wantsPings(client)) {
      throw const RequestError(
        'not_found',
        'this device has notifications off',
      );
    }
    try {
      await waker.send(pingOf(_told ?? {}, _clock()));
    } on RtdbError catch (error) {
      _failed(error);
      throw RequestError('upstream_unavailable', error.message, retry: true);
    }
    signals.ok(.notify);
    return {};
  }
}

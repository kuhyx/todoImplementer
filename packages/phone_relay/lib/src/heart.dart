/// Says that this worker lives, at `presence/workers/<worker>`.
library;

import 'dart:io';

import 'package:phone_relay/src/stop.dart';
import 'package:phone_relay/src/tree_diff.dart';
import 'package:rtdb_relay_dart/rtdb_relay_pc.dart';

/// Writes one beat each [kBeat].
class Heart {
  /// Beats as [worker] for the server of [version] and [build]. [lanes] tells
  /// what runs now.
  new(
    this._db,
    this.worker, {
    required String version,
    required String build,
    required this.lanes,
    DateTime Function()? clock,
  }) : _clock = clock ?? DateTime.now,
       _base = {
         'host': Platform.localHostname,
         'pid': pid,
         'version': version,
         'build': build,
         'started': (clock ?? DateTime.now)().millisecondsSinceEpoch,
       };

  final RtdbClient _db;

  /// The name of the worker.
  final String worker;

  /// The requests that run now.
  final Json Function() lanes;

  final DateTime Function() _clock;
  final Json _base;

  /// How far the clock of the database was from the one of this PC at the last
  /// beat, in ms. A phone reads the times of a claim with it.
  int skew = 0;

  /// Writes one beat.
  Future<void> beat() async {
    final sent = _clock().millisecondsSinceEpoch;
    final written = await _db.put(
      '${_db.layout.root}/presence/workers/$worker',
      {..._base, 'beat': kServerTime, 'lanes': lanes(), 'skew_ms': skew},
    );
    if (written case {'beat': final int beat}) skew = beat - sent;
  }

  /// Beats until [stop]; throws when the database does not take one.
  Future<void> run(Stop stop) async {
    while (!stop.isOver) {
      await beat();
      await stop.pause(kBeat);
    }
  }
}

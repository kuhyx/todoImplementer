/// Serves the phone, and after any failure tells the board and tries again.
///
/// It fails closed (guard 8): until the sign-in and the passphrase both work
/// it writes nothing and serves nothing.
library;

import 'dart:async';

import 'package:crdt_sync/crdt_sync.dart' show Argon2Params;
import 'package:phone_relay/src/board_server.dart';
import 'package:phone_relay/src/connection.dart';
import 'package:phone_relay/src/done_log.dart';
import 'package:phone_relay/src/guards.dart';
import 'package:phone_relay/src/handlers.dart';
import 'package:phone_relay/src/heart.dart';
import 'package:phone_relay/src/night.dart';
import 'package:phone_relay/src/pinger.dart';
import 'package:phone_relay/src/publisher.dart';
import 'package:phone_relay/src/relay_server.dart';
import 'package:phone_relay/src/signals.dart';
import 'package:phone_relay/src/stop.dart';
import 'package:phone_relay/src/sweep.dart';
import 'package:phone_relay/src/wake.dart';
import 'package:rtdb_relay_dart/rtdb_relay_pc.dart';

const _retries = [
  Duration(seconds: 5),
  Duration(seconds: 15),
  Duration(minutes: 1),
];
const _sweepEvery = Duration(minutes: 10);

/// What the server that starts the worker says of itself.
typedef Release = ({String version, String build});

/// The relay around one [board].
class RelayWorker {
  /// Keeps its files below the run [root].
  new(
    this.board, {
    required this.connection,
    required this.root,
    required this.release,
    required this.signals,
    this.log = logToStderr,
    this.endpoint,
    this.params = Argon2Params.recommended,
    this.retries = _retries,
  });

  /// The server of the board.
  final BoardServer board;

  /// Where the database is and who this is.
  final Connection connection;

  /// The run root.
  final String root;

  /// The live server.
  final Release release;

  /// The banners of the board.
  final Signals signals;

  /// Where trouble is reported.
  final RelayLog log;

  /// Another database, for a test.
  final Endpoint? endpoint;

  /// How the passphrase makes the key; a test takes a fast way.
  final Argon2Params params;

  /// Before each new try; the last one stays.
  final List<Duration> retries;

  final Stop _stop = .new();
  final Completer<void> _ready = Completer();
  Stop? _serving;
  RelayServer? _server;

  /// Ends when it serves for the first time.
  Future<void> get ready => _ready.future;

  /// Serves until [stop].
  Future<void> run() async {
    for (var tries = 0; !_stop.isOver; tries++) {
      final serving = _serving = Stop();
      try {
        await _serve(serving, onReady: () => tries = 0);
      } on Object catch (error) {
        final why = error is BoardAway ? '$error' : describeError(error);
        signals.fail(.relay, why);
        log('WARNING', 'not serving: $why');
      } finally {
        serving.end();
      }
      await _stop.pause(retries[tries.clamp(0, retries.length - 1)]);
    }
  }

  /// Takes no new request, and lets those that run end, for [drain] at most.
  Future<void> stop({Duration drain = const Duration(minutes: 1)}) async {
    _stop.end();
    final server = _server;
    if (server != null) {
      await server.stop();
      await Future.any([
        Future.wait(server.running),
        Future<void>.delayed(drain),
      ]);
    }
    _serving?.end();
  }

  Source _source(String path) =>
      (tag) => board.read(path, tag: tag, isBuilt: true);

  Future<void> _serve(Stop stop, {required void Function() onReady}) async {
    final worker = await workerId(root);
    final db = await connection.open(
      endpoint ?? await connection.endpoint(),
      params: params,
    );
    try {
      final night = Night.of(connection.environment);
      final pinger = Pinger(
        db,
        Waker(db),
        signals: signals,
        stop: stop,
        night: night,
        log: log,
      );
      final publisher = Publisher(
        db,
        {for (final name in kNodes) name: _source('/api/$name')},
        signals: signals,
        onBoard: pinger.onBoard,
        log: log,
      );
      final guards = Guards(DoneLog('$root/relay/done.jsonl', log: log));
      final server = _server = RelayServer(
        db,
        worker,
        handlersOf(board, publisher, pinger, night: night),
        guards,
        log: log,
      );
      final heart = Heart(
        db,
        worker,
        version: release.version,
        build: release.build,
        lanes: () => guards.lanes,
      );
      // Before the stream: too many requests would end it.
      await sweep(db, DateTime.now());
      await publisher.start();
      if (_stop.isOver) return;
      signals
        ..ok(.relay)
        ..ok(.notify);
      onReady();
      if (!_ready.isCompleted) _ready.complete();
      log('INFO', 'serving as $worker');
      await Future.wait([
        server.run(),
        publisher.run(stop),
        heart.run(stop),
        _sweeps(db, guards, stop),
      ], eagerError: true);
    } finally {
      stop.end();
      // Else its stream connects again and again.
      await _server?.stop();
      _server = null;
      db.close();
    }
  }

  Future<void> _sweeps(RtdbClient db, Guards guards, Stop stop) async {
    while (!stop.isOver) {
      await stop.pause(_sweepEvery);
      if (stop.isOver) return;
      await sweep(
        db,
        DateTime.now(),
        isAnswered: (rid) => guards.done[rid] != null,
      );
    }
  }
}

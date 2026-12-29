/// One write to the database that may hang on a dead connection: it goes out
/// again by itself, or when he says so (kuhy, 2026-12-29: 7fedabfb-4).
library;

import 'dart:async';

import 'package:todo_implementer/sync/load_steps.dart';

/// He gave the request up.
class SendCancelled implements Exception {
  /// Creates the end of a request he cancelled.
  const new();
}

/// How long a write may stand still before it goes out once more: the phone's
/// connection can be dead with nothing to say so.
const kSendPatience = Duration(seconds: 8);

/// How many tries may be on their way at once without a tap of his.
const kSendTries = 3;

/// Runs [put] until one try lands, or until [seen] says that one did: the
/// answer to it can get lost too. A try more takes a connection of its own,
/// for the hung one is still busy; [put] must be safe to land twice (the PC
/// answers one rid once). Fails when every try failed, or he cancelled.
Future<void> sendTries(
  Future<Object?> Function() put,
  LoadTrack track, {
  Future<void>? seen,
  Duration patience = kSendPatience,
}) {
  final landed = Completer<void>();
  Timer? still;
  var out = 0;

  void land() {
    if (!landed.isCompleted) landed.complete();
  }

  Future<void> go() async {
    out++;
    try {
      await track.run(put);
      land();
    } on Object catch (error, trace) {
      out--;
      if (out == 0 && !landed.isCompleted) landed.completeError(error, trace);
    }
  }

  void wait() {
    still?.cancel();
    if (landed.isCompleted || out >= kSendTries) return;
    still = Timer(patience, () {
      unawaited(go());
      wait();
    });
  }

  track
    ..onMoved = wait
    ..retry = (() => unawaited(go()))
    ..cancel = () {
      if (!landed.isCompleted) landed.completeError(const SendCancelled());
    };
  unawaited(seen?.then((_) => land()));
  unawaited(go());
  wait();
  return landed.future.whenComplete(() {
    still?.cancel();
    track
      ..onMoved = null
      ..retry = null
      ..cancel = null
      ..drop();
  });
}

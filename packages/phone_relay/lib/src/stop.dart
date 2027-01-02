/// Ends the loops of one connection together.
library;

import 'dart:async';

/// Becomes over once, and wakes each loop that waits.
class Stop {
  final Completer<void> _done = Completer();

  /// Whether the loops must end.
  bool get isOver => _done.isCompleted;

  /// Ends with them.
  Future<void> get done => _done.future;

  /// Ends the loops.
  void end() {
    if (!isOver) _done.complete();
  }

  /// Waits for [time], or less when it is over.
  Future<void> pause(Duration time) async {
    final over = Completer<void>();
    final timer = Timer(time, over.complete);
    await Future.any([over.future, done]);
    timer.cancel();
  }
}

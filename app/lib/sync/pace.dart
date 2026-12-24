/// How often a published node is read again while its counter keeps moving.
///
/// The board moves up to once a second and one read of it is 296 KB, the
/// sessions 3.5 MB (2026-12-24: 2.7 GB in a day, nearly all of it with the
/// app in front). A plain `await for` over the counter also kept every move
/// that came during a read, and read once more for each.
library;

import 'dart:async';

/// Says when to read: once at the start, then for the moves of a counter,
/// at most one read per [gap]. Moves during a read or a gap become one.
class Pace {
  /// Creates the pace.
  new(this.gap);

  /// The least time between two reads.
  final Duration gap;

  final _ends = <void Function()>{};

  /// Ends the gap: the user just changed something and waits to see it.
  void hurry() => _ends.toList().forEach((end) => end());

  /// The first read (null), then the newest of the [moves] for each later one.
  Stream<int?> reads(Stream<int> moves) {
    late final StreamController<int?> out;
    StreamSubscription<int>? sub;
    Timer? timer;
    var due = true;
    int? newest;
    late final void Function() end;
    void offer() {
      if (!due || timer != null || out.isPaused) return;
      due = false;
      out.add(newest);
      timer = Timer(gap, end);
    }

    end = () {
      timer?.cancel();
      timer = null;
      offer();
    };
    out = StreamController(
      onListen: () {
        _ends.add(end);
        // Before the first read, so a move during it is not lost.
        sub = moves.listen(
          (rev) {
            newest = rev;
            due = true;
            offer();
          },
          onError: out.addError,
          onDone: () {
            if (due) out.add(newest);
            due = false;
            unawaited(out.close());
          },
        );
        offer();
      },
      onResume: offer,
      onCancel: () {
        _ends.remove(end);
        timer?.cancel();
        return sub?.cancel();
      },
    );
    return out.stream;
  }

  /// What [read] gives at each of the [reads]; null and a failed read show
  /// nothing, so the page keeps what it has until the next one.
  ///
  /// Not an `await for`: an `async*` sees a cancel only at its next `yield`,
  /// so a closed page would read the whole node once more.
  Stream<T> each<T extends Object>(
    Stream<int> moves,
    Future<T?> Function(int? moved) read,
  ) => reads(moves)
      .asyncMap((moved) async {
        try {
          return await read(moved);
        } on Object {
          return null;
        }
      })
      .expand((next) => [?next]);
}

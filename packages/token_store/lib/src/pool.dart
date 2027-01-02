/// Work on many files in other isolates.
library;

import 'dart:collection';
import 'dart:isolate';
import 'dart:math';

const int _workers = 6;

// This many items go to an isolate at once: to start one takes time too.
const int _chunk = 8;

// A function of its own: a closure in [mapAside] would hold the queue as well,
// and a queue of futures cannot go to an isolate.
Future<List<R>> _aside<T, R>(List<T> chunk, R Function(T item) work) =>
    Isolate.run(() => [for (final item in chunk) work(item)]);

/// The time for a run was over before all of the items were done.
class OutOfTime implements Exception {
  /// [done] of [all] items are done.
  const new(this.done, this.all);

  /// How many are done.
  final int done;

  /// How many there are.
  final int all;
}

/// What [work] gives for each of [items], in their order. From [pool] items on
/// other isolates do it, [workers] at a time and [chunk] items each: what
/// [work] holds must be able to go to one.
///
/// After [until] it starts nothing more, ends what runs, and throws
/// [OutOfTime]. At least one part is done by then, so a [work] that keeps what
/// it found comes to an end over some runs.
Stream<R> mapAside<T, R>(
  List<T> items,
  R Function(T item) work, {
  required int pool,
  int chunk = _chunk,
  int workers = _workers,
  DateTime? until,
}) async* {
  bool isOver(int at) =>
      at > 0 && until != null && DateTime.now().isAfter(until);
  if (items.length < pool) {
    for (final (at, item) in items.indexed) {
      if (isOver(at)) throw OutOfTime(at, items.length);
      yield work(item);
    }
    return;
  }
  final waiting = Queue<Future<List<R>>>();
  for (var at = 0; at < items.length; at += chunk) {
    if (isOver(at)) {
      await Future.wait(waiting);
      throw OutOfTime(at, items.length);
    }
    final part = items.sublist(at, min(at + chunk, items.length));
    // Who stops listening waits for none of these.
    waiting.add(_aside(part, work)..ignore());
    if (waiting.length < workers) continue;
    yield* Stream.fromIterable(await waiting.removeFirst());
  }
  while (waiting.isNotEmpty) {
    yield* Stream.fromIterable(await waiting.removeFirst());
  }
}

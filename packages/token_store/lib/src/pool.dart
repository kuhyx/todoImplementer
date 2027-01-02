/// Work on many files in other isolates.
library;

import 'dart:collection';
import 'dart:isolate';
import 'dart:math';

const int _workers = 6;
const int _chunk = 8;

// A function of its own: a closure in [mapAside] would hold the queue as well,
// and a queue of futures cannot go to an isolate.
Future<List<R>> _aside<T, R>(List<T> chunk, R Function(T item) work) =>
    Isolate.run(() => [for (final item in chunk) work(item)]);

/// What [work] gives for each of [items], in their order. From [pool] items on
/// other isolates do it: what [work] holds must be able to go to one.
Stream<R> mapAside<T, R>(
  List<T> items,
  R Function(T item) work, {
  required int pool,
}) async* {
  if (items.length < pool) {
    for (final item in items) {
      yield work(item);
    }
    return;
  }
  final waiting = Queue<Future<List<R>>>();
  for (var at = 0; at < items.length; at += _chunk) {
    final chunk = items.sublist(at, min(at + _chunk, items.length));
    // Who stops listening waits for none of these.
    waiting.add(_aside(chunk, work)..ignore());
    if (waiting.length < _workers) continue;
    yield* Stream.fromIterable(await waiting.removeFirst());
  }
  while (waiting.isNotEmpty) {
    yield* Stream.fromIterable(await waiting.removeFirst());
  }
}

/// What a result costs because it stays in the context.
///
/// Every later call of the same file reads it again from the cache, until a
/// compaction drops it or the session ends; that is mostly far more than the
/// call that fetched it. A context below [kDropRatio] of the one before shows
/// the compaction.
library;

import 'package:token_store/src/prices.dart';
import 'package:token_store/src/rows.dart';

/// A context that shrinks below this part of the one before was compacted.
const double kDropRatio = 0.7;

/// Takes the calls and the results in their order and prices them at the end.
class CarryTracker {
  final List<({String model, int context, double write})> _calls = [];
  final List<({int start, int tokens, Cost cost})> _results = [];

  /// A call of the API; [write] is the price of its cache write, as a multiple
  /// of plain input.
  void turn(String model, int context, [double write = kWrite5m]) =>
      _calls.add((model: model, context: context, write: write));

  /// A result that came before the next call.
  void result(Cost cost, int tokens) =>
      _results.add((start: _calls.length, tokens: tokens, cost: cost));

  /// Adds to each result what it cost.
  ///
  /// The first call after it writes it to the cache, and all calls from there
  /// to the next compaction read it.
  void settle(PriceBook book) {
    final size = _calls.length;
    // The first call at or after this one that starts a new context.
    final cut = List.filled(size + 1, size);
    for (var at = size - 1; at >= 0; at--) {
      final isDropped =
          at > 0 && _calls[at].context < kDropRatio * _calls[at - 1].context;
      cut[at] = isDropped ? at : cut[at + 1];
    }
    final reads = [0.0];
    for (final call in _calls) {
      reads.add(reads.last + book.forModel(call.model).cacheRead);
    }
    for (final (:start, :tokens, :cost) in _results) {
      if (start >= size) continue;
      final end = cut[start + 1];
      final call = _calls[start];
      final price = book.forModel(call.model).input;
      cost
        ..createUsd += tokens * call.write * price / kPerMillion
        ..carryUsd += tokens * (reads[end] - reads[start]) / kPerMillion
        ..carryCalls += end - start;
    }
  }
}

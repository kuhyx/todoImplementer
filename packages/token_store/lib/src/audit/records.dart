/// The window of an audit, and one turn from the records of one message.
/// Python: `tokens/audit/records.py` and `tokens/audit/imagecost.py`.
library;

import 'dart:math';

import 'package:token_store/src/audit/model.dart';
import 'package:token_store/src/prices.dart';
import 'package:token_store/src/record.dart';

/// The first and the last second, both in the window.
typedef Window = (double, double);

/// Whether [record] is in [window]; one without a date always is.
bool isInWindow(Json record, Window? window) {
  final stamp = stampOf(record);
  return window == null ||
      stamp == null ||
      (window.$1 <= stamp && stamp <= window.$2);
}

/// The first and the last date in a file, also outside of the window.
///
/// A window that has both cuts nothing off: what was read of the file then
/// holds for each such window.
class Bounds {
  /// The first date; null without one.
  double? low;

  /// The last date; null without one.
  double? high;

  /// Takes the date of [record] in.
  void see(Json record) {
    final stamp = stampOf(record);
    if (stamp == null) return;
    low = min(low ?? stamp, stamp);
    high = max(high ?? stamp, stamp);
  }

  /// Whether every date is in [window].
  bool isInside(Window window) =>
      (low == null || window.$1 <= low!) &&
      (high == null || high! <= window.$2);
}

/// The cache writes of [usage] for an hour and for 5 minutes: they have
/// different prices.
Map<String, int> cacheSplit(Json usage) {
  final nested = objectOf(usage['cache_creation']) ?? const {};
  return {
    for (final (key, name) in const [
      ('ephemeral_1h_input_tokens', kCache1h),
      ('ephemeral_5m_input_tokens', kCache5m),
    ])
      if (nested[key] case final int tokens) name: tokens,
  };
}

Turn _merge(Turn held, Turn extra) => (
  // Each record has the whole usage; an early one can lack the output.
  usage: {
    for (final key in {...held.usage.keys, ...extra.usage.keys})
      key: max(held.usage[key] ?? 0, extra.usage[key] ?? 0),
  },
  context: max(held.context, extra.context),
  model: held.model,
  isSidechain: held.isSidechain,
  messageId: held.messageId,
  // Each record has its own calls.
  toolCalls: held.toolCalls + extra.toolCalls,
  timestamp: held.timestamp,
);

/// Makes one turn of the records of one message that follow each other, and
/// drops a message that comes again later.
class TurnMerger {
  Turn? _held;
  final Set<String> _seen = {};

  /// More records of a turn may follow.
  bool get isHolding => _held != null;

  /// Takes the [turn] of one record; gives the turn that is done by that.
  Turn? push(Turn turn) {
    final (held, id) = (_held, turn.messageId);
    if (held != null && id.isNotEmpty && id == held.messageId) {
      _held = _merge(held, turn);
      return null;
    }
    final done = flush();
    if (id.isEmpty || _seen.add(id)) _held = turn;
    return done;
  }

  /// Gives the last turn.
  Turn? flush() {
    final done = _held;
    _held = null;
    return done;
  }
}

/// The weighted tokens of sending images again: about each turn after an image
/// reads it from the cache, until a compaction drops it.
///
/// The [events] are turns and calls in the order of the transcript.
double imageCostOf(Iterable<Object> events) {
  final weight = kWeights['cache_read_input_tokens']!;
  var live = 0;
  int? previous;
  var total = 0.0;
  for (final event in events) {
    if (event is AuditCall && event.isImage) live += event.resultTokens;
    if (event is! Turn) continue;
    if (previous != null && event.context < previous * kCompactionDrop) {
      live = 0;
    }
    total += live * weight;
    previous = event.context;
  }
  return total;
}

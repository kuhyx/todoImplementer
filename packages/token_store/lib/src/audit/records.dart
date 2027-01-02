/// The window of an audit, and what images cost after they were read.
/// Python: `tokens/audit/records.py` and `tokens/audit/imagecost.py`.
library;

import 'dart:math';

import 'package:token_store/src/audit/model.dart';
import 'package:token_store/src/carry.dart';
import 'package:token_store/src/record.dart';

/// The first and the last second, both in the window.
typedef Window = (double, double);

/// Whether the time [stamp] of a record is in [window]; no time always is.
bool isInWindow(double? stamp, Window? window) =>
    window == null ||
    stamp == null ||
    (window.$1 <= stamp && stamp <= window.$2);

/// What a window cuts off of a file: its start when dates are before it, its
/// end when dates are after it.
typedef Cut = (double?, double?);

/// The first and the last date in a file, also outside of the window.
///
/// A window that has both cuts nothing off: what was read of the file then
/// holds for each such window.
class Bounds {
  /// Starts with the dates that are known.
  new([this.low, this.high]);

  /// The first date; null without one.
  double? low;

  /// The last date; null without one.
  double? high;

  /// Takes the time of a record in.
  void see(double? stamp) {
    if (stamp == null) return;
    low = min(low ?? stamp, stamp);
    high = max(high ?? stamp, stamp);
  }

  /// Where [window] cuts the file.
  Cut cutBy(Window window) => (
    low != null && low! < window.$1 ? window.$1 : null,
    high != null && high! > window.$2 ? window.$2 : null,
  );

  /// Whether every date is in [window].
  bool isInside(Window window) => cutBy(window) == (null, null);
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
    if (previous != null && event.context < previous * kDropRatio) live = 0;
    total += live * weight;
    previous = event.context;
  }
  return total;
}

/// Active time: the gaps between records, without the idle ones.
///
/// A gap longer than [kIdleGap] counts as zero. The runs of a main session and
/// of its subagents, read on different days, still add up exactly.
library;

import 'dart:math';

/// A longer gap means that nobody worked, in seconds.
const double kIdleGap = 300;

/// A run of records: its first and its last second.
typedef Span = (double, double);

/// The runs that [stamps] make, in any order.
List<Span> intervals(Iterable<double> stamps) =>
    intervalsUnion([for (final stamp in stamps) (stamp, stamp)]);

/// The seconds that [spans] cover together, from [low] up to [high].
double measure(
  Iterable<Span> spans, {
  double low = double.negativeInfinity,
  double high = double.infinity,
}) {
  var total = 0.0;
  for (final (start, end) in intervalsUnion(spans)) {
    total += max(0, min(end, high) - max(start, low));
  }
  return total;
}

/// The union of [spans]; a gap of up to [kIdleGap] closes.
List<Span> intervalsUnion(Iterable<Span> spans) {
  final sorted = spans.toList()
    ..sort((a, b) {
      final order = a.$1.compareTo(b.$1);
      return order != 0 ? order : a.$2.compareTo(b.$2);
    });
  final out = <Span>[];
  for (final (start, end) in sorted) {
    if (out.isNotEmpty && start - out.last.$2 <= kIdleGap) {
      out.last = (out.last.$1, max(out.last.$2, end));
    } else {
      out.add((start, end));
    }
  }
  return out;
}

/// The middle of some numbers, their percentiles and their groups. Python:
/// `tokens_api/context_growth_stats.py` and the module `statistics`.
library;

import 'dart:math';

/// The number that the part [share] of [values] does not pass.
T? percentile<T extends num>(List<T> values, double share) {
  if (values.isEmpty) return null;
  final order = [...values]..sort();
  return order[max(0, (share * order.length).ceil() - 1)];
}

/// The [shares] of [values], as `p50`.
Map<String, Object?> percentiles<T extends num>(
  List<T> values,
  List<double> shares,
) {
  final order = [...values]..sort();
  return {
    for (final share in shares)
      'p${(share * 100).round()}': percentile(order, share),
  };
}

/// The last of [edges] that is not over [value].
int bucketAt(num value, List<num> edges) =>
    max(0, edges.takeWhile((edge) => edge <= value).length - 1);

/// The middle one of [values]; null without any.
double? medianOf(Iterable<double> values) {
  final order = [...values]..sort();
  if (order.isEmpty) return null;
  final half = order.length ~/ 2;
  return order.length.isOdd ? order[half] : (order[half - 1] + order[half]) / 2;
}

/// The numbers of the A/B test of subagents: rates with their 95% intervals
/// (Wilson, Newcombe) and the verdict.
library;

import 'dart:math';

import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

/// With fewer in an arm there is no verdict.
const int kMinArm = 20;

const double _z = 1.96;

/// How one subagent did.
typedef Outcome = ({
  String key,
  double ts,
  double usd,
  double duration,
  bool isRedone,
  bool isFollowedUp,
  bool isError,
  bool isCorrected,
  String tag,
});

/// What is counted of an [Outcome].
final Map<String, bool Function(Outcome row)> kRates = {
  'redo': (row) => row.isRedone,
  'followup': (row) => row.isFollowedUp,
  'error': (row) => row.isError,
  'correction': (row) => row.isCorrected,
};

/// The 95% interval of Wilson for [count] of [size].
(double, double) wilson(int count, int size) {
  if (size == 0) return (0, 1);
  const square = _z * _z;
  final part = count / size;
  final middle = part + square / (2 * size);
  final spread =
      _z * sqrt(part * (1 - part) / size + square / (4 * size * size));
  final whole = 1 + square / size;
  return (max(0, (middle - spread) / whole), min(1, (middle + spread) / whole));
}

Json _difference(int count1, int size1, int count2, int size2) {
  final part1 = size1 == 0 ? 0.0 : count1 / size1;
  final part2 = size2 == 0 ? 0.0 : count2 / size2;
  final (low1, high1) = wilson(count1, size1);
  final (low2, high2) = wilson(count2, size2);
  final diff = part1 - part2;
  double length(double a, double b) => sqrt(a * a + b * b);
  return {
    'diff': diff,
    'low': diff - length(part1 - low1, high2 - part2),
    'high': diff + length(high1 - part1, part2 - low2),
  };
}

Json _mean(List<double> values) {
  final size = values.length;
  if (size == 0) return {'mean': 0.0, 'low': 0.0, 'high': 0.0};
  final mean = pythonSum(values) / size;
  final squares = [for (final value in values) (value - mean) * (value - mean)];
  final variance = size > 1 ? pythonSum(squares) / (size - 1) : 0.0;
  final half = _z * sqrt(variance / size);
  return {'mean': mean, 'low': mean - half, 'high': mean + half};
}

Map<String, int> _counts(List<Outcome> rows) => {
  for (final MapEntry(:key, value: test) in kRates.entries)
    key: rows.where(test).length,
};

Json _arm(List<Outcome> rows) {
  final tags = <String, int>{};
  for (final row in rows) {
    tags.update(row.tag, (n) => n + 1, ifAbsent: () => 1);
  }
  Json rate(int count) {
    final (low, high) = wilson(count, rows.length);
    return {
      'k': count,
      'rate': rows.isEmpty ? null : count / rows.length,
      'low': low,
      'high': high,
    };
  }

  return {
    'n': rows.length,
    for (final MapEntry(:key, :value) in _counts(rows).entries)
      key: rate(value),
    'usd': _mean([for (final row in rows) row.usd]),
    'duration_s': _mean([for (final row in rows) row.duration]),
    'tags': tags,
  };
}

/// Red only when Sonnet is redone or corrected more often and the two
/// intervals do not touch.
Json _banner(List<Outcome> sonnet, List<Outcome> opus, String label) {
  final size = min(sonnet.length, opus.length);
  if (size < kMinArm) return {'level': 'grey', 'text': '$label: n=$size'};
  final (ours, theirs) = (_counts(sonnet), _counts(opus));
  for (final name in const ['redo', 'correction']) {
    final (count1, count2) = (ours[name]!, theirs[name]!);
    final (low, _) = wilson(count1, sonnet.length);
    final (_, high) = wilson(count2, opus.length);
    if (count1 / sonnet.length > count2 / opus.length && low > high) {
      return {
        'level': 'red',
        'text':
            '$name: Sonnet $count1/${sonnet.length}'
            ' > $count2/${opus.length}',
      };
    }
  }
  return {'level': 'green', 'text': '$label: n=$size'};
}

/// What the board shows of one test.
Json compareArms(
  List<Outcome> sonnet,
  List<Outcome> opus,
  int unjoined,
  String label,
) {
  final (ours, theirs) = (_counts(sonnet), _counts(opus));
  return {
    'arms': {'sonnet': _arm(sonnet), 'opus': _arm(opus)},
    'diffs': {
      for (final name in kRates.keys)
        name: _difference(
          ours[name]!,
          sonnet.length,
          theirs[name]!,
          opus.length,
        ),
    },
    'unjoined': unjoined,
    'banner': _banner(sonnet, opus, label),
  };
}

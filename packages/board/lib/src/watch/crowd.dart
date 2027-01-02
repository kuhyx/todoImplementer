/// How much of the CPU time that a build left over other work used.
/// Python: `runner/crowd.py`.
library;

import 'dart:math';

import 'package:board/src/watch/cpus.dart';
import 'package:board/src/watch/pc.dart';

/// The seconds that each CPU [pids] may use was busy since the PC started,
/// with whatever work.
Map<int, double> coresOf(Pc pc, List<int> pids) {
  final may = pids
      .map(pc.affinity)
      .nonNulls
      .fold<Cpus>(Cpus.none, (all, some) => all | some);
  final found = <int, double>{};
  for (final line in pc.read('${pc.proc}/stat').split('\n')) {
    final words = wordsOf(line);
    if (words.isEmpty || !words.first.startsWith('cpu')) continue;
    final cpu = int.tryParse(words.first.substring(3));
    if (cpu == null || (may & Cpus.of([cpu])).isEmpty) continue;
    found[cpu] = busyTicks(words) / kTick;
  }
  return found;
}

/// The ticks that a `cpu` line of `/proc/stat` counts as work: all but idle
/// and waiting for a disk.
int busyTicks(List<String> words) {
  final ticks = words.sublist(1, 9).map(int.parse).toList();
  return ticks.fold(0, (a, b) => a + b) - ticks[3] - ticks[4];
}

/// The share of the CPU time that a build left over in [span] s and other work
/// used; 1 when nobody counted. And the least share of [span] the build needs
/// by itself: with all the CPU time of the others on top of its own [used] it
/// is no faster than that.
(double, double) crowd(
  Map<int, double> last,
  Map<int, double> now,
  double span,
  double used,
) {
  final both = now.keys.where(last.containsKey).toList();
  if (both.isEmpty) return (1, 0);
  final busy = both.fold<double>(0, (all, n) => all + now[n]! - last[n]!);
  final others = max<double>(0, busy - used);
  return (
    min(1, others / max(both.length * span - used, 0.01)),
    used / max(used + others, 0.01),
  );
}

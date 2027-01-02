/// How long a held build would have taken with the PC to itself.
/// Python: `runner/contention.py`.
///
/// A build over 60 s is its repo's problem only when it would take over 60 s
/// without the other builds. So a stretch counts less when:
/// - its threads stood ready and other work had the CPUs (`crowd.dart`); its
///   own threads queue too, and a CPU limit of its own scope holds them back;
/// - it stood still while other work kept the disk busy or had the memory. A
///   wait for a page that was pushed out is both, and only the longer counts.
///
/// A stretch that nobody could measure counts in full: missing data makes a
/// build look slow, never contended.
library;

import 'dart:math';

import 'package:board/src/watch/crowd.dart';
import 'package:board/src/watch/waits.dart';
import 'package:python_compat/python_compat.dart';

const double _gap = 15; // s: a longer stretch says too little.
const double _seen = 0.25; // The least share of the CPU time we must see.
const double _quietDisk = 50000000; // Bytes per s, in the slowest way there is.
const double _others = 100000000; // Bytes per s: less keeps no disk busy.

/// How long a stretch of [wall] s would have taken had its threads never
/// waited [delay] s for other work. Threads that wait for each other are no
/// contention, so it is at least [cpu] s over the [width] CPUs.
double aloneOf(double wall, double cpu, double delay, double width) {
  if (wall <= 0) return 0;
  final busy = cpu + delay;
  final saved = busy > 0 ? delay * min(1, wall / busy) : 0;
  return min(wall, max(wall - saved, cpu / max(width, 0.01)));
}

double _sum(Iterable<double> all) => all.fold(0, (a, b) => a + b);

double _real(Object? value) => (value! as num).toDouble();

List<List<Object?>> _pairs(Object? value) => [
  for (final pair in value! as List<Object?>) pair! as List<Object?>,
];

/// What one held build used and waited for, from the moment it got its slot.
class Meter {
  /// It got the slot at [since].
  new(this.since) : last = since;

  /// As [toJson] wrote it, or the Python half. Throws a [TypeError] when it is
  /// something else.
  factory fromJson(Map<String, Object?> data) {
    final quota = data['quota'] as List<Object?>?;
    final counters = data['counters'] as Map<String, Object?>?;
    return Meter(_real(data['since']))
      ..last = _real(data['last'])
      ..alone = _real(data['alone'])
      ..cpu = _real(data['cpu'])
      ..waited = _real(data['waited'])
      ..stalled = _real(data['stalled'])
      ..disk = _real(data['disk'])
      ..unknown = _real(data['unknown'])
      .._loads.addAll((data['loads']! as List<Object?>).map(_real))
      .._quota = quota == null ? null : (quota[0]! as int, quota[1]! as int)
      ..throttled = (data['throttled'] as num?)?.toDouble()
      .._threads = {
        for (final [n, pair] in _pairs(data['seen']))
          n! as int: switch (pair! as List<Object?>) {
            [final ran, final stood] => (_real(ran), _real(stood)),
            _ => (0, 0),
          },
      }
      .._counters = counters == null ? null : Waits.fromJson(counters)
      .._held = {
        for (final [scope, s] in _pairs(data['held']))
          scope! as String: _real(s),
      }
      .._busy = {
        for (final [n, s] in _pairs(data['busy'])) n! as int: _real(s),
      };
  }

  /// When it got the slot.
  final double since;

  /// When we last looked.
  double last;

  /// The seconds it would have taken so far without other work.
  double alone = 0;

  /// The seconds of CPU time it used.
  double cpu = 0;

  /// The seconds its threads stood ready without a CPU, added up.
  double waited = 0;

  /// The seconds it stood still because other work had the memory.
  double stalled = 0;

  /// The seconds it stood still because other work kept the disk busy.
  double disk = 0;

  /// The seconds nobody measured. They count in full.
  double unknown = 0;

  /// The share of the periods in which its CPU limit ran out.
  double? throttled;

  final List<double> _loads = [];
  (int, int)? _quota;
  Threads _threads = {};
  Waits? _counters;
  Map<String, double> _held = {};
  Map<int, double> _busy = {};

  /// How long it held the slot up to the last look.
  double get wall => max(0, last - since);

  /// The average load of the PC over the hold.
  double? get load => _loads.isEmpty ? null : _sum(_loads) / _loads.length;

  /// For the file of the held builds: the Python half reads it too.
  Map<String, Object?> toJson() => {
    'since': since,
    'last': last,
    'alone': alone,
    'cpu': cpu,
    'waited': waited,
    'stalled': stalled,
    'disk': disk,
    'unknown': unknown,
    'loads': _loads,
    'throttled': throttled,
    'quota': _quota == null ? null : [_quota!.$1, _quota!.$2],
    'seen': [
      for (final MapEntry(:key, value: (ran, stood)) in _threads.entries)
        [
          key,
          [ran, stood],
        ],
    ],
    'counters': _counters?.toJson(),
    'held': [
      for (final MapEntry(:key, :value) in _held.entries) [key, value],
    ],
    'busy': [
      for (final MapEntry(:key, :value) in _busy.entries) [key, value],
    ],
  };

  /// The seconds of this stretch that it waited for memory and for a disk
  /// because of other work. Its busiest thread did nothing for [idle] s, the
  /// most it can have stood still.
  (double, double) _stillIn(Waits? now, double span, double idle) {
    final before = _counters;
    _counters = now;
    if (before == null || now == null || now.group != before.group) {
      return (0, 0); // Nobody counted: the time counts as its own.
    }
    final memory = now.hits == before.hits
        ? min(idle, now.memory - before.memory)
        : 0.0;
    // Less than before: a process ended and took its count along.
    final moved = now.moved - before.moved;
    final isBusy =
        moved >= 0 && now.disks - before.disks - moved >= _others * span;
    final disk = isBusy
        ? min(idle, now.still * span) - moved / _quietDisk
        : 0.0;
    return (max(0, memory), max(0, disk));
  }

  /// Adds the stretch since the last look: the CPU seconds of the tree in
  /// [total], its live threads, and its other waits.
  void look(
    double now,
    double total,
    Threads threads,
    double cpus, {
    Waits? counters,
    Map<String, double> held = const {},
    Map<int, double> busy = const {},
  }) {
    final span = now - last;
    if (span <= 0) return;
    final each = <(double, double)>[];
    for (final MapEntry(:key, value: (ran, stood)) in threads.entries) {
      // A thread we did not know began in this stretch.
      final (ranThen, stoodThen) = _threads[key] ?? (0, 0);
      each.add((max(0, ran - ranThen), max(0, stood - stoodThen)));
    }
    final ran = _sum(each.map((one) => one.$1));
    final stood = _sum(each.map((one) => one.$2));
    final own = _sum(
      held.entries.map(
        (one) => max(0, one.value - (_held[one.key] ?? one.value)),
      ),
    );
    final used = max(ran, total - cpu);
    final isKnown = threads.isNotEmpty && span <= _gap && ran >= _seen * used;
    final busiest = each.fold<double>(
      0,
      (most, one) => max(most, one.$1 + one.$2),
    );
    final (memory, waits) = _stillIn(counters, span, max(0, span - busiest));
    final still = isKnown
        ? min(max(memory, waits), max<double>(0, span - used / max(cpus, 0.01)))
        : 0.0;
    final (share, least) = crowd(_busy, busy, span, used);
    final took = aloneOf(span - still, used, max(0, stood - own) * share, cpus);
    alone += isKnown ? max(took, (span - still) * least) : span;
    if (waits > memory) {
      disk += still;
    } else {
      stalled += still;
    }
    if (!isKnown) unknown += span;
    cpu += used;
    waited += stood;
    last = now;
    _threads = threads;
    _held = held;
    _busy = busy;
  }

  /// Adds the load of the PC and the counters of the CPU limit at this look.
  void surroundings(double? load, (int, int)? quota) {
    if (load != null) _loads.add(load);
    if (quota == null) return;
    final from = _quota;
    // Fewer than before: it moved to a group with a limit of its own.
    if (from == null || quota.$1 < from.$1 || quota.$2 < from.$2) {
      _quota = quota;
      return;
    }
    final ran = quota.$1 - from.$1;
    if (ran > 0) throttled = (quota.$2 - from.$2) / ran;
  }

  /// The numbers for a ticket.
  String get text {
    String whole(double value) => pythonFixed(value, 0);
    return [
      'about ${whole(alone)} s without other work',
      '${whole(cpu)} s CPU',
      "${whole(waited)} s of its threads' time waiting for a CPU",
      if (stalled >= 1)
        '${whole(stalled)} s without memory, as other work had it',
      if (disk >= 1)
        '${whole(disk)} s waiting for a disk that other work kept busy',
      if (throttled case final share?)
        'CPU limit hit in ${whole(share * 100)}% of the time',
      if (load case final load?) 'load ${whole(load)}',
      if (unknown >= 1) '${whole(unknown)} s not measured',
    ].join(', ');
  }
}

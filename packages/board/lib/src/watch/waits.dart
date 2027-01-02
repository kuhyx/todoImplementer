/// What a held build waits for, as the kernel counts it.
/// Python: `runner/contention.py`.
library;

import 'dart:io';
import 'dart:math';

import 'package:board/src/places.dart';
import 'package:board/src/watch/pc.dart';

const double _nano = 1000000000;
const double _micro = 1000000;
const int _sector = 512; // Bytes, whatever the disk itself uses.
const int _looks = 4; // A build that reads many files wakes for each.
const Duration _apart = Duration(milliseconds: 20);

/// Of each thread: the seconds on a CPU, and ready without one.
typedef Threads = Map<int, (double, double)>;

/// The counters of the group a build runs in, and what it read and wrote.
class Waits {
  /// What the kernel says now.
  const new({
    required this.group,
    required this.memory,
    required this.hits,
    required this.still,
    required this.moved,
    required this.disks,
  });

  /// As [toJson] wrote it.
  factory fromJson(Map<String, Object?> data) => Waits(
    group: data['group']! as String,
    memory: (data['memory']! as num).toDouble(),
    hits: data['hits']! as int,
    still: (data['still']! as num).toDouble(),
    moved: (data['moved']! as num).toDouble(),
    disks: (data['disks']! as num).toDouble(),
  );

  /// The folder of the group.
  final String group;

  /// The seconds in which none of its processes could run, as all that had
  /// work waited for memory.
  final double memory;

  /// How often it hit a memory limit of its own.
  final int hits;

  /// The share of the looks just now in which no thread ran and one waited for
  /// a disk.
  final double still;

  /// The bytes its processes read from disks and wrote to them.
  final double moved;

  /// The bytes that all work on the PC read and wrote.
  final double disks;

  /// For the file of the held builds.
  Map<String, Object?> toJson() => {
    'group': group,
    'memory': memory,
    'hits': hits,
    'still': still,
    'moved': moved,
    'disks': disks,
  };
}

/// Each live thread's time on a CPU and its wait for one.
///
/// The wait includes the time a CPU limit held it back.
Threads threadsOf(Pc pc, List<int> pids) => {
  for (final pid in pids)
    for (final thread in pc.threads(pid))
      if (wordsOf(pc.read('${pc.proc}/$pid/task/$thread/schedstat')) case [
        final ran,
        final stood,
        ...,
      ])
        thread: (int.parse(ran) / _nano, int.parse(stood) / _nano),
};

/// The group of [pid] and those above it, the nearest first.
List<String> groupsOf(Pc pc, int pid) {
  final names = (pc.group(pid) ?? '')
      .split('/')
      .where((name) => name.isNotEmpty)
      .toList();
  return [
    for (var end = names.length; end > 0; end--)
      '${pc.groups}/${names.take(end).join('/')}',
  ];
}

/// How many CPUs [pids] may use at once: the smallest limit above any of them,
/// else all.
double widthOf(Pc pc, List<int> pids) {
  var cpus = Platform.numberOfProcessors.toDouble();
  for (final group in {for (final pid in pids) ...groupsOf(pc, pid)}) {
    if (wordsOf(pc.read('$group/cpu.max')) case [final most, final period]) {
      final quota = int.tryParse(most); // `max`: no limit here.
      if (quota != null) cpus = min(cpus, quota / int.parse(period));
    }
  }
  return cpus;
}

/// The periods of the nearest CPU limit above [pid], and those in which it ran
/// out; null when there is no limit.
(int, int)? periodsOf(Pc pc, int pid) {
  for (final group in groupsOf(pc, pid)) {
    final counts = numbersIn(pc.read('$group/cpu.stat'));
    final periods = counts['nr_periods'] ?? 0;
    if (periods != 0) return (periods, counts['nr_throttled'] ?? 0);
  }
  return null;
}

/// The seconds that the CPU limit of each scope held its own threads back. The
/// limit of a slice is shared with other work.
Map<String, double> heldBack(Pc pc, List<int> pids) => {
  for (final group in {for (final pid in pids) ...groupsOf(pc, pid)})
    if (group.endsWith('.scope'))
      if (countIn(pc.read('$group/cpu.stat'), 'throttled_usec', ' ')
          case final count?)
        group: count / _micro,
};

/// The share of a few quick looks in which no thread ran and at least one
/// waited for a disk.
double stillOf(Pc pc, List<int> pids) {
  var seen = 0;
  for (var look = 0; look < _looks; look++) {
    if (look > 0) pc.rest(_apart);
    final states = {
      for (final pid in pids)
        for (final thread in pc.threads(pid))
          _stateIn(pc.read('${pc.proc}/$pid/task/$thread/stat')),
    };
    if (states.contains('D') && !states.contains('R')) seen++;
  }
  return seen / _looks;
}

String _stateIn(String stat) {
  final at = stat.lastIndexOf(')') + 2;
  return at < stat.length ? stat[at] : '';
}

/// The bytes read from the real disks of the PC and written to them.
double _disks(Pc pc) {
  final blocks = '${pc.system}/block';
  var all = 0;
  for (final disk in pc.namesIn(blocks)) {
    if (FileSystemEntity.typeSync('$blocks/$disk/device') == .notFound) {
      continue;
    }
    final words = wordsOf(pc.read('$blocks/$disk/stat'));
    if (words.length > 6) {
      all += _sector * (int.parse(words[2]) + int.parse(words[6]));
    }
  }
  return all.toDouble();
}

/// The counters of the group that most of [pids] are in; null when nobody
/// counts one of them.
Waits? waitsOf(Pc pc, List<int> pids) {
  final many = <String, int>{};
  for (final pid in pids) {
    final group = groupsOf(pc, pid).firstOrNull;
    if (group != null) many.update(group, (n) => n + 1, ifAbsent: () => 1);
  }
  if (many.isEmpty) return null;
  final most = many.values.reduce(max);
  final group = many.keys.firstWhere((name) => many[name] == most);
  final memory = countIn(pc.read('$group/memory.pressure'), 'full ', 'total=');
  final hits = countIn(pc.read('$group/memory.events.local'), 'max ', ' ');
  if (memory == null || hits == null) return null;
  var moved = 0;
  for (final text in [for (final pid in pids) pc.of(pid, 'io')]) {
    moved += countIn(text, 'read_bytes:', ' ') ?? 0;
    moved += countIn(text, 'write_bytes:', ' ') ?? 0;
  }
  return Waits(
    group: group,
    memory: memory / _micro,
    hits: hits,
    still: stillOf(pc, pids),
    moved: moved.toDouble(),
    disks: _disks(pc),
  );
}

/// The load of the PC; null when it does not say.
double? loadOf(Pc pc) =>
    double.tryParse(pc.read('${pc.proc}/loadavg').split(' ').first);

/// Where [pid] works; null when it is gone.
String? folderOfPid(Pc pc, int pid) {
  try {
    return Link('${pc.proc}/$pid/cwd').targetSync();
  } on FileSystemException {
    return null;
  }
}

/// The name of the card that owns the run folder [pid] works in; null outside
/// [root].
String? runOf(Pc pc, int pid, String root) {
  final folder = folderOfPid(pc, pid);
  return folder == null || folder == root || !isIn(folder, root)
      ? null
      : folder.substring(root.length + 1).split('/').first;
}

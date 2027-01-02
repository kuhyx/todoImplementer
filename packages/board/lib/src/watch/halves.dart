/// Builds that run at once each keep to a part of the processor with its own
/// cache. Python: `runner/halves.py`.
///
/// The PC's 24 threads are two halves of 6 cores. Two APK builds at once took
/// 50 to 54 s on both halves together, and 45.6 s with a half each. Work of
/// the kernel's idle class shares cores with a build too, so it keeps to the
/// half with the least building on it. While a game has one half, that work
/// keeps to the last third of the cores that are left.
///
/// Only the CPUs a thread may use change, so a stopped server leaves the rest
/// to Linux. A thread that chose its own CPUs keeps them.
library;

import 'dart:math';

import 'package:board/src/watch/cpus.dart';
import 'package:board/src/watch/pc.dart';

/// The CPUs a build counts for at least: a young one has not shown its use.
const double kNeed = 3;
const double _move = 3; // CPUs: the caches start empty on the other half.
const double _scan = 10; // s between two searches for emulators.
const double _fade = 0.3; // The weight of the newest look.

/// What a held build does: its processes, and the CPU seconds they used.
typedef Use = ({Set<int> pids, double cpu});

/// A held build or an emulator, and where it runs.
class Piece {
  /// It counts for [least] CPUs at least.
  new(this.pids, this.cpu, this._at, {this.least = 0, this.use = 0, this.half});

  /// Its processes.
  Set<int> pids;

  /// The seconds it used up to the last look.
  double cpu;
  double _at;

  /// The CPUs it counts for at least.
  final double least;

  /// The CPUs it uses, smoothed.
  double use;

  /// The half it runs on; null for all threads.
  int? half;

  /// The CPUs it counts for.
  double get size => max(use, least);

  /// Takes over its processes and CPU time of [now].
  void look(Use found, double now) {
    if (now > _at) {
      use += _fade * (max(0, found.cpu - cpu) / (now - _at) - use);
    }
    pids = found.pids;
    cpu = found.cpu;
    _at = now;
  }
}

/// The groups of CPUs that share a cache, the one with the lowest CPU first.
List<Cpus> cachesOf(Pc pc) {
  final found = {
    for (final cpu in cpuNamesOf(pc))
      Cpus.parse(pc.read('${pc.cpus}/$cpu/cache/index3/shared_cpu_list')).bits,
  }..remove(0);
  return found.map(Cpus.new).toList()
    ..sort((a, b) => a.first.compareTo(b.first));
}

/// The names of the folders of the CPUs.
Iterable<String> cpuNamesOf(Pc pc) =>
    pc.namesIn(pc.cpus).where(RegExp(r'^cpu[0-9]+$').hasMatch);

/// The CPUs that the groups above kuhy's programs leave them; none when
/// nothing limits them.
Cpus allowedOf(Pc pc) {
  final names = pc.manager.split('/');
  for (var end = names.length; end > 1; end--) {
    final file = '${names.take(end).join('/')}/cpuset.cpus.effective';
    final text = pc.read(file);
    if (text.isNotEmpty) return Cpus.parse(text);
  }
  return Cpus.none;
}

/// Both threads of the last third of the cores in [cpus], one core at least.
Cpus lastCores(Pc pc, Cpus cpus) {
  final cores = <int>{};
  for (final cpu in cpus.numbers) {
    final file = '${pc.cpus}/cpu$cpu/topology/thread_siblings_list';
    final core = Cpus.parse(pc.read(file)) & cpus;
    cores.add(core.isEmpty ? Cpus.of([cpu]).bits : core.bits);
  }
  final ordered = cores.map(Cpus.new).toList()
    ..sort((a, b) => a.first.compareTo(b.first));
  return ordered
      .skip(ordered.length - max(1, ordered.length ~/ 3))
      .fold(Cpus.none, (all, core) => all | core);
}

List<double> _loads(List<Piece> pieces, int count) => [
  for (var half = 0; half < count; half++)
    pieces.where((p) => p.half == half).fold(0, (all, p) => all + p.size),
];

int _least(List<double> loads) => loads.indexOf(loads.reduce(min));

/// Gives each of [pieces] its half. It keeps the one it has, unless one move
/// evens the halves out. With [company] other work runs behind the pieces, so
/// one alone keeps to a half too.
void place(List<Piece> pieces, int count, {bool company = false}) {
  if (pieces.length < 2 && !company) {
    for (final piece in pieces) {
      piece.half = null;
    }
    return;
  }
  final loads = _loads(pieces, count);
  final fresh = pieces.where((p) => p.half == null).indexed.toList()
    ..sort((a, b) {
      final bySize = b.$2.size.compareTo(a.$2.size);
      return bySize != 0 ? bySize : a.$1.compareTo(b.$1);
    });
  for (final (_, piece) in fresh) {
    final half = piece.half = _least(loads);
    loads[half] += piece.size;
  }
  final full = loads.indexOf(loads.reduce(max));
  final free = _least(loads);
  final gap = loads[full] - loads[free];
  (double, Piece)? best;
  for (final piece in pieces.where((p) => p.half == full && p.size > 0)) {
    final after = (gap - 2 * piece.size).abs();
    if (best == null || after <= best.$1) best = (after, piece);
  }
  if (best != null && best.$1 + _move <= gap) best.$2.half = free;
}

/// The half for the work behind the [pieces]: the one they use least, or its
/// last one, [half], when that is about as free.
int aside(List<Piece> pieces, int count, int? half) {
  final loads = _loads(pieces, count);
  final free = _least(loads);
  return half == null || loads[half] - loads[free] >= _move ? free : half;
}

/// The processes in the groups that get only the CPU time nothing else wants:
/// slices, and the groups right below one.
Set<int> backgroundOf(Pc pc) {
  final found = <int>{};
  void collect(String folder) {
    found.addAll(pc.members(folder));
    for (final name in pc.foldersIn(folder)) {
      collect('$folder/$name');
    }
  }

  bool isIdle(String folder) => pc.read('$folder/cpu.idle').trim() == '1';
  for (final slice in pc.foldersIn(pc.manager)) {
    if (!slice.endsWith('.slice')) continue;
    final folder = '${pc.manager}/$slice';
    if (isIdle(folder)) {
      collect(folder);
      continue;
    }
    for (final name in pc.foldersIn(folder)) {
      if (isIdle('$folder/$name')) collect('$folder/$name');
    }
  }
  return found;
}

/// Keeps the pieces of work apart.
class Halves {
  /// Reads the caches of [pc]. With one cache there is nothing to do.
  new(this.pc) : halves = cachesOf(pc) {
    _ours.addAll([
      all,
      ...halves,
      for (final half in halves) lastCores(pc, half),
    ]);
  }

  /// The PC.
  final Pc pc;

  /// The CPUs of each cache.
  final List<Cpus> halves;

  /// All CPUs.
  late final Cpus all = halves.fold(Cpus.none, (all, half) => all | half);

  final Map<Object, Piece> _pieces = {};
  final Set<Cpus> _ours = {}; // A thread on other CPUs chose them itself.
  List<int> _emulators = [];
  double _next = 0;
  int? _behind; // The half of the work behind the builds.

  /// Places every held build of [builds] and every emulator of the board.
  void look(Map<Object, Use> builds, {double? at}) {
    if (halves.length < 2) return;
    final now = at ?? pc.clock;
    if (now >= _next) {
      _next = now + _scan;
      _emulators = [
        for (final pid in pc.pids)
          if (pc.isEmulator(pid) && (pc.group(pid) ?? '').contains('/$kSlice/'))
            pid,
      ];
    }
    final seen = <Object, (Use, double)>{
      for (final MapEntry(:key, :value) in builds.entries) key: (value, kNeed),
      for (final pid in _emulators)
        if (pc.stat(pid) case final stat when stat.isNotEmpty)
          'emulator $pid': (
            (pids: {pid}, cpu: Pc.ticks(stat, withChildren: false) / kTick),
            0,
          ),
    };
    for (final key in _pieces.keys.toList()) {
      if (seen.containsKey(key)) continue;
      // What lives on after the build is no part of it.
      _pin(_pieces.remove(key)!.pids, all);
    }
    for (final MapEntry(:key, value: (use, least)) in seen.entries) {
      _pieces
          .putIfAbsent(key, () => Piece(use.pids, use.cpu, now, least: least))
          .look(use, now);
    }
    _put(backgroundOf(pc), isBuilding: builds.isNotEmpty);
  }

  void _put(Set<int> behind, {required bool isBuilding}) {
    final pieces = _pieces.values.toList();
    final company = behind.isNotEmpty && isBuilding;
    final free = allowedOf(pc);
    final left = [
      for (final half in halves)
        if ((half & free).isNotEmpty) half & free,
    ];
    if (left.length == 1) {
      // A game has the other half. The kernel keeps the builds to this one.
      final small = lastCores(pc, left.single);
      _ours.addAll([left.single, small]);
      for (final piece in pieces) {
        _pin(piece.pids, all);
      }
      _pin(behind, company ? small : all);
      return;
    }
    place(pieces, halves.length, company: company);
    _behind = company ? aside(pieces, halves.length, _behind) : null;
    for (final piece in pieces) {
      _pin(piece.pids, _cpusOf(piece.half));
    }
    _pin(behind, _cpusOf(_behind));
  }

  Cpus _cpusOf(int? half) => half == null ? all : halves[half];

  /// Lets every thread of [pids] run on [cpus] only. One whose CPUs we did not
  /// choose stays as it is.
  void _pin(Set<int> pids, Cpus cpus) {
    for (final thread in pids.expand(pc.threads)) {
      final now = pc.affinity(thread);
      if (now == null || now == cpus || !_ours.contains(now)) continue;
      pc.setAffinity(thread, cpus);
    }
  }
}

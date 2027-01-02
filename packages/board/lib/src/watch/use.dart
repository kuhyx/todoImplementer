/// What the work that is no build uses of the PC. Python: `runner/company.py`.
library;

import 'dart:collection';
import 'dart:io';
import 'dart:math';

import 'package:board/src/watch/cpus.dart';
import 'package:board/src/watch/crowd.dart';
import 'package:board/src/watch/disk.dart';
import 'package:board/src/watch/halves.dart';
import 'package:board/src/watch/pc.dart';

/// The builds at once at most.
const int kMany = 3;
const double _window = 15; // s that the use is averaged over.
const double _least = 6; // s of it at least, before it says anything.
const double _busy = 0.9; // Share of the time: the disk is full from here on,
const double _slow = 1; // when each request takes so many ms.
const double _half = 0.5; // Share of the time: a hot disk is full by then.

/// The cores that the builds may use: the threads of one share it, and a game
/// takes half of them.
int coresFor(Pc pc) {
  final free = allowedOf(pc);
  final cores = {
    for (final cpu in cpuNamesOf(pc))
      Cpus.parse(pc.read('${pc.cpus}/$cpu/topology/thread_siblings_list')).bits,
  }..remove(0);
  final count = cores
      .where((core) => free.isEmpty || (Cpus(core) & free).isNotEmpty)
      .length;
  return count > 0 ? count : Platform.numberOfProcessors;
}

typedef _Look = ({double at, double others, int asked, int waited, int busy});

/// What the work that is no build uses of the CPUs, and how full the disk is.
class PcUse {
  /// [disk] is the number of the disk; [_most] is what to say until we looked
  /// for long enough.
  new(this.pc, String? disk, {required this._most})
    : _stat = disk == null ? null : '${pc.blocks}/$disk/stat',
      _heat = Heat(pc, disk);

  /// The PC.
  final Pc pc;
  final String? _stat;
  final Heat _heat;
  final Queue<_Look> _seen = Queue();
  Map<Object, double> _builds = {};
  double _own = 0; // The CPU seconds of all builds while we looked.
  int _most;

  /// How many builds the PC holds at [now]. [builds] are the CPU seconds that
  /// each held one used so far.
  int look(double now, Map<Object, double> builds) {
    for (final MapEntry(:key, :value) in builds.entries) {
      _own += max(0, value - (_builds[key] ?? 0));
    }
    _builds = {...builds};
    final all = wordsOf(pc.read('${pc.proc}/stat').split('\n').first);
    final disk = _stat == null ? const <int>[] : _numbers(_stat);
    _seen.add((
      at: now,
      others: busyTicks(all) / kTick - _own,
      asked: disk.length > 9 ? disk[0] + disk[4] : 0,
      waited: disk.length > 9 ? disk[3] + disk[7] : 0,
      busy: disk.length > 9 ? disk[9] : 0,
    ));
    while (now - _seen.first.at > _window) {
      _seen.removeFirst();
    }
    final isHot = _heat.look();
    final _Look(:at, :others, :asked, :waited, :busy) = _seen.first;
    final last = _seen.last;
    final span = now - at;
    if (span < _least) return _most;
    final share = (last.busy - busy) / (span * 1000);
    final isFull =
        (share >= _busy &&
            last.waited - waited >= _slow * (last.asked - asked)) ||
        (isHot && share >= _half);
    final free = coresFor(pc) - (last.others - others) / span;
    return _most = isFull ? 1 : _rounded(free / kNeed).clamp(1, kMany);
  }

  List<int> _numbers(String path) =>
      wordsOf(pc.read(path)).map(int.parse).toList();
}

/// As Python rounds: a half goes to the even number.
int _rounded(double value) {
  final down = value.floor();
  final rest = value - down;
  if (rest == 0.5) return down.isEven ? down : down + 1;
  return value.round();
}

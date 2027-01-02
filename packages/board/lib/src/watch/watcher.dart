/// Watches the builds that hold a slot. Python: `runner/holdceiling.py`.
///
/// A holder whose tree does nothing for two minutes gives its slot on: it gets
/// SIGUSR1, and its wrapper lets go of the lock while the tool runs on. One
/// that uses CPU, moves data or starts processes is never cut. The checks of
/// the board are not watched; they have limits of their own.
library;

import 'dart:io';

import 'package:board/src/queue/build_queue.dart';
import 'package:board/src/queue/room.dart';
import 'package:board/src/queue/ticket.dart';
import 'package:board/src/watch/behind.dart';
import 'package:board/src/watch/company.dart';
import 'package:board/src/watch/crowd.dart';
import 'package:board/src/watch/disk_share.dart';
import 'package:board/src/watch/halves.dart';
import 'package:board/src/watch/heavy.dart';
import 'package:board/src/watch/meter.dart';
import 'package:board/src/watch/pc.dart';
import 'package:board/src/watch/saved.dart';
import 'package:board/src/watch/strays.dart';
import 'package:board/src/watch/waits.dart';
import 'package:python_compat/python_compat.dart';

const String _wrapper = 'buildlock.sh';
const double _sweep = 60; // s between two searches for left browsers.
const double _trace = 0.01; // CPUs that still count as doing nothing.
const double _dataTrace = 100; // Bytes per s that do, too.

/// What the tree of a build did so far.
typedef Sample = ({double cpu, int data, Set<int> pids, bool isInDisk});

/// What the tree of [root] did so far.
Sample sampleOf(Pc pc, int root) {
  var ticks = 0;
  var data = 0;
  var isInDisk = false;
  final pids = pc.tree(root);
  for (final pid in pids) {
    final stat = pc.stat(pid);
    ticks += Pc.ticks(stat);
    isInDisk = isInDisk || stat.firstOrNull == 'D';
    final moved = pc.of(pid, 'io');
    data += countIn(moved, 'rchar:', ' ') ?? 0;
    data += countIn(moved, 'wchar:', ' ') ?? 0;
  }
  return (
    cpu: ticks / kTick,
    data: data,
    pids: pids.toSet(),
    isInDisk: isInDisk,
  );
}

class _Seen {
  new(this.sample, this.at) : quietSince = at;

  Sample sample;
  double at;
  final double quietSince;
}

/// Who hears that a build lost its slot: the card, and the text for it.
typedef Tell = void Function(String card, String text);

/// Watches the builds.
class Watcher {
  /// The queue is in [base], the runs are in the run root of [heavy].
  new(
    this.pc,
    this.base, {
    required this.heavy,
    required this.tell,
    required this.warn,
    this.halves,
    this.disk,
    this.company,
    this.behind,
    this.quiet = 120,
  });

  /// The PC.
  final Pc pc;

  /// The folder of the queue.
  final String base;

  /// Writes down the slow ones.
  final HeavyBuilds heavy;

  /// Tells the card of a build that lost its slot.
  final Tell tell;

  /// Takes a line for the journal.
  final void Function(String line) warn;

  /// Keeps the builds apart on the processor; null leaves them as they are.
  final Halves? halves;

  /// Keeps the disk free for the builds.
  final DiskShare? disk;

  /// Says how many builds may run at once.
  final Company? company;

  /// Puts other work behind the builds.
  final Behind? behind;

  /// The seconds after which a holder that does nothing loses its slot.
  final double quiet;

  final Map<(int, int), _Seen> _seen = {};
  final Map<(int, int), Held> _held = {};
  bool? _isSaved; // Whether the file has any build; null: not read yet.
  double _nextSweep = 0;

  /// Measures, and cuts a holder that was quiet for too long.
  Future<void> tick() async {
    if (pc.clock >= _nextSweep) {
      _nextSweep = pc.clock + _sweep;
      stopLeftBrowsers(pc);
    }
    final held = await measure();
    final live = {for (final build in held) (build.number, build.pid)};
    _seen.removeWhere((key, _) => !live.contains(key));
    held.forEach(_look);
  }

  /// Looks at what each held build uses and waits for, writes down the heavy
  /// ones, and gives the held tickets.
  Future<List<Ticket>> measure() async {
    final queue = listing(base);
    final held = [
      for (final build in queue)
        if (build.state == 'held' &&
            pc.of(build.pid, 'cmdline').contains(_wrapper))
          build,
    ];
    if (_isSaved == null) _resume(held);
    final live = {for (final build in held) (build.number, build.pid)};
    for (final key in _held.keys.toList()) {
      if (!live.contains(key)) _ended(_held.remove(key)!);
    }
    final used = {
      for (final build in held) (build.number, build.pid): await _weigh(build),
    };
    final builds = {for (final use in used.values) ...use.pids};
    behind?.look(builds); // First: the halves keep it off the builds' cores.
    // One that fills the PC runs with no other build: it needs both halves.
    final whole = {
      for (final build in held)
        if (isWhole(build)) (build.number, build.pid),
    };
    halves?.look({
      for (final MapEntry(:key, :value) in used.entries)
        if (!whole.contains(key)) key: value,
    });
    await company?.look(
      queue,
      used.map((key, use) => MapEntry(key, use.cpu)),
      _held.map((key, one) => MapEntry(key, one.meter)),
    );
    disk?.look(builds);
    if (_held.isNotEmpty || _isSaved!) {
      saveHeld(base, _held.values);
      _isSaved = _held.isNotEmpty;
    }
    return held;
  }

  /// Goes on with what the board before a restart measured. A build that ended
  /// meanwhile counts up to there.
  void _resume(List<Ticket> held) {
    final since = {
      for (final build in held) (build.number, build.pid): build.since,
    };
    final known = loadHeld(base);
    _isSaved = known.isNotEmpty;
    for (final one in known) {
      final key = (one.ticket.number, one.ticket.pid);
      if (since[key] == one.ticket.since) {
        _held[key] = one;
      } else {
        _ended(one); // Its number and pid may be those of a new build.
      }
    }
  }

  Future<Use> _weigh(Ticket build) async {
    final now = pc.now;
    final age = heldFor(build, now);
    final one = _held.putIfAbsent((
      build.number,
      build.pid,
    ), () => Held(build, Meter(now - age)))..ticket = build;
    final Sample(:cpu, :pids) = sampleOf(pc, build.pid);
    final meter = one.meter;
    // The wrapper's own waits are those of the queue, before it held a slot.
    final own = pids.where((pid) => pid != build.pid).toList()..sort();
    meter
      ..look(
        now,
        cpu,
        threadsOf(pc, own),
        widthOf(pc, [build.pid, ...own]),
        counters: waitsOf(pc, own),
        held: heldBack(pc, own),
        busy: coresOf(pc, own),
      )
      ..surroundings(loadOf(pc), periodsOf(pc, build.pid));
    final use = (pids: pids, cpu: cpu);
    if (age < kHeavy) return use;
    if (!one.asked) {
      one.asked = true;
      final card = _cardOf(build);
      if (card != null) {
        one.repo =
            await heavy.repoIn('${pc.proc}/${build.pid}/cwd') ??
            heavy.repoOf(card);
      }
    }
    final repo = one.repo;
    if (repo != null && !one.filed && meter.alone >= kHeavy) {
      one.filed = true;
      heavy.file(build, repo, now, meter);
    }
    return use;
  }

  /// The card of [build], else the run folder its wrapper works in.
  String? _cardOf(Ticket build) =>
      build.card != '?' ? build.card : runOf(pc, build.pid, base);

  /// Writes down a build that held its slot for too long.
  void _ended(Held one) {
    final Held(:ticket, :meter, :repo, :filed) = one;
    company?.ended(ticket, meter);
    if (meter.wall < kHeavy) return;
    heavy.note(ticket, repo, meter);
    if (repo == null || filed) return;
    if (isOwnFault(meter)) {
      heavy.file(ticket, repo, meter.last, meter);
    } else {
      heavy.overload(ticket, repo, meter.last, meter);
    }
  }

  void _look(Ticket build) {
    final key = (build.number, build.pid);
    final sample = sampleOf(pc, build.pid);
    final now = pc.clock;
    final seen = _seen[key];
    if (seen == null || _hasMoved(seen, sample, now)) {
      _seen[key] = _Seen(sample, now);
      return;
    }
    seen
      ..sample = sample
      ..at = now;
    if (now - seen.quietSince < quiet) return;
    _seen.remove(key);
    _cut(build);
  }

  bool _hasMoved(_Seen seen, Sample sample, double now) {
    final Sample(:cpu, :data, :pids) = seen.sample;
    final gap = now - seen.at < 0.1 ? 0.1 : now - seen.at;
    return sample.isInDisk ||
        pids.length != sample.pids.length ||
        !pids.containsAll(sample.pids) ||
        sample.cpu - cpu > _trace * gap ||
        sample.data - data > _dataTrace * gap;
  }

  void _cut(Ticket build) {
    if (!pc.signal(build.pid, ProcessSignal.sigusr1)) return;
    final time = pythonGeneral(quiet);
    warn(
      'build lock taken back from ${build.command}: no CPU, disk or new '
      'process for $time s; the next build in the queue runs, this one runs '
      'on without the lock (ticket ${build.number}, pid ${build.pid})',
    );
    final card = _cardOf(build);
    if (card != null) tell(card, 'reclaimed: ${build.command}, $time s');
  }
}

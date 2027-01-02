/// Puts what a session computes besides its builds behind the held builds.
/// Python: `runner/behind.py`.
///
/// While a build is held, a command of a session that uses two CPUs in two
/// windows in a row goes to a group of the kernel's idle class: it gets all
/// that nothing else wants. The whole command goes, from the shell that
/// `claude` started down, as a compile is a thousand short processes. One
/// window is not enough: the kernel adds what an ended build used to its
/// parent at once. `claude` itself never goes, nor does a program of kuhy's
/// own. A card's command goes to a group inside the slice of the board, with a
/// CPU limit. All that the commands of one terminal left running counts as
/// one, and of these only what computes goes.
library;

import 'dart:io';

import 'package:board/src/places.dart';
import 'package:board/src/watch/pc.dart';
import 'package:board/src/watch/strays.dart';

const String _terminals = 'todoimplbehind.slice';
const String _cards = '$kSlice/$kCardsBehind';
const String _builds = '$kSlice/todoimpl-builds'; // For one without a home.
const String _most = '800000 100000'; // 8 CPUs, as the side jobs have.
const String _last = '1'; // The kernel's lowest disk weight.
const double _full = 2; // CPUs.
const double _idle = 0.1; // Of the average: what uses less stays.
const double _window = 3; // s at least; it ends with the next look.
const String _ofClaude = 'CLAUDECODE=1';
final RegExp _cardScope = RegExp(r'^tmux-spawn-.*\.scope$');

/// What a session, or a command of it that ended, runs.
class _Command {
  const new(this.ticks, this.tree, this.goes, this.part);

  /// The clock ticks it used so far.
  final int ticks;
  final List<int> tree;

  /// The group for it, below kuhy's systemd.
  final String goes;

  /// The commands with the same one count together: its first process, or the
  /// group it was left in.
  final Object part;
}

/// Moves the commands.
class Behind {
  /// Looks at the terminals of [pc].
  new(this.pc) : _at = pc.clock, _strays = Strays(pc);

  /// The PC.
  final Pc pc;

  final Strays _strays;
  double _at;
  Map<int, int> _seen = {}; // First process -> its ticks at `_at`.
  Set<Object> _busy = {}; // The parts that were busy in the window before.
  final Map<int, String> _homes = {}; // Moved process -> where it was.

  String _path(String group) => '${pc.manager}/$group';

  /// Moves what computes now. [builds] are all processes of the held builds.
  void look(Set<int> builds) {
    final moved = {
      for (final group in const [_terminals, _cards])
        for (final pid in pc.members(_path(group))) pid: group,
    };
    _homes.removeWhere((pid, _) => !moved.containsKey(pid));
    for (final MapEntry(key: pid, value: group) in moved.entries) {
      if (!builds.contains(pid) && !(group == _cards && pc.isEmulator(pid))) {
        continue;
      }
      final home = _home(pid);
      final isThere = home != null && isRealFolder(home);
      _move([pid], isThere ? home : _path(_builds));
    }
    if (moved.isNotEmpty) _follow(moved, builds);
    final now = pc.clock;
    final passed = now - _at;
    if (passed < _window) return;
    final commands = builds.isEmpty ? <int, _Command>{} : _commands(builds);
    final used = {
      for (final MapEntry(key: top, value: one) in commands.entries)
        top: one.ticks - (_seen[top] ?? one.ticks),
    };
    final parts = <Object, List<int>>{};
    for (final MapEntry(key: top, value: one) in commands.entries) {
      (parts[one.part] ??= []).add(top);
    }
    final busy = <Object>{};
    for (final MapEntry(key: part, value: tops) in parts.entries) {
      final all = tops.fold(0, (sum, top) => sum + used[top]!);
      if (all < _full * kTick * passed) continue;
      busy.add(part);
      if (!_busy.contains(part)) continue;
      for (final top in tops) {
        if (used[top]! < _idle * all / tops.length) continue;
        final one = commands[top]!;
        for (final pid in one.tree) {
          _homes[pid] = _group(pid);
        }
        _move(one.tree, _path(one.goes));
      }
    }
    _at = now;
    _seen = {
      for (final MapEntry(key: top, value: one) in commands.entries)
        top: one.ticks,
    };
    _busy = busy;
  }

  /// A browser of a moved command leaves its group; it follows at once.
  void _follow(Map<int, String> moved, Set<int> builds) {
    for (final MapEntry(key: browser, value: pids) in _strays.look().entries) {
      final line = [browser, ...pc.above(browser)];
      final group = line.map((pid) => moved[pid]).nonNulls.firstOrNull;
      if (group == null || line.any(builds.contains)) continue;
      _move(pids, _path(group));
    }
  }

  /// Each command of the sessions, by its first process.
  Map<int, _Command> _commands(Set<int> builds) {
    final strays = [for (final pids in _strays.look().values) ...pids];
    final terminals = _path(kTerminals);
    final found = {
      for (final scope in pc.foldersIn(terminals))
        if (scope.endsWith('.scope'))
          ..._below(
            pc.members('$terminals/$scope'),
            builds,
            strays,
            isCard: false,
          ),
    };
    // One look at all cards: a walk of a session is in the group of the walks.
    final cards = [
      for (final group in pc.foldersIn(pc.slice))
        if (_cardScope.hasMatch(group) || group == kWalks)
          ...pc.members('${pc.slice}/$group'),
    ];
    return {...found, ..._below(cards, builds, strays, isCard: true)};
  }

  Map<int, _Command> _below(
    List<int> pids,
    Set<int> builds,
    List<int> strays, {
    required bool isCard,
  }) {
    final sessions = pids.where(pc.isSession).toSet();
    if (sessions.isEmpty && !isCard) return const {}; // A program of kuhy's.
    final known = pids.toSet();
    final ticks = <int, int>{};
    final kids = <int, List<int>>{};
    int look(int pid) {
      final stat = pc.stat(pid);
      ticks[pid] = Pc.ticks(stat);
      return stat.length > 15 ? int.parse(stat[1]) : 0;
    }

    for (final pid in known) {
      final parent = look(pid);
      if (sessions.contains(pid) || builds.contains(pid)) continue;
      if (isCard && pc.isEmulator(pid)) continue;
      (kids[parent] ??= []).add(pid);
    }
    final tops = <int, Object>{
      for (final session in sessions)
        for (final kid in kids[session] ?? const <int>[]) kid: kid,
    };
    for (final MapEntry(key: parent, value: left) in kids.entries) {
      if (known.contains(parent) || !pc.isOrphan(parent)) continue;
      for (final pid in left) {
        if (isCard || _isOfClaude(pid)) tops[pid] = _group(pid);
      }
    }
    // After those left: one whose command has ended may be anybody's.
    for (final pid in strays) {
      final parent = look(pid);
      if (!builds.contains(pid)) (kids[parent] ??= []).add(pid);
    }
    final found = <int, _Command>{};
    for (final MapEntry(key: top, value: part) in tops.entries) {
      final tree = [top];
      for (var i = 0; i < tree.length; i++) {
        tree.addAll(kids[tree[i]] ?? const []);
      }
      final all = tree.fold(0, (sum, pid) => sum + ticks[pid]!);
      found[top] = _Command(all, tree, isCard ? _cards : _terminals, part);
    }
    return found;
  }

  bool _isOfClaude(int pid) =>
      pc.of(pid, 'environ').split('\x00').contains(_ofClaude);

  String _group(int pid) => '${pc.groups}${pc.group(pid) ?? ''}';

  /// The group of the session that [pid] runs below, else the one its command
  /// came from.
  String? _home(int pid) {
    var came = _homes[pid];
    for (final above in pc.above(pid)) {
      if (pc.isSession(above)) return _group(above);
      came ??= _homes[above];
    }
    return came;
  }

  void _move(List<int> pids, String group) {
    final isBehind = group == _path(_terminals) || group == _path(_cards);
    try {
      if (isBehind || group == _path(_builds)) Directory(group).createSync();
      if (isBehind) pc.put('$group/cpu.idle', '1');
      if (group == _path(_cards)) pc.put('$group/cpu.max', _most);
    } on FileSystemException {
      return; // No such class here: then nothing goes there.
    }
    if (isBehind) _weigh(group);
    for (final pid in pids) {
      try {
        pc.move(pid, group);
      } on FileSystemException {
        continue; // It is gone.
      }
    }
  }

  void _weigh(String group) {
    try {
      pc.put('$group/io.weight', _last);
    } on FileSystemException {
      return; // The disk is not shared by weight here.
    }
  }
}

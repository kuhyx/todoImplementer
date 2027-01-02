/// Takes a walk over many files out of its card's group, so that the disk
/// limit holds while the card builds. Python: `runner/walks.py`.
///
/// A process of a card that is no part of a held build and reads much in two
/// windows in a row goes to the group of the walks. One window is not enough:
/// the kernel adds what an ended child read to its parent at once. The session
/// itself never goes, as all that it starts later would follow. A search goes
/// to the group of the searches, also one of a session that kuhy started
/// himself. His own `find` stays.
library;

import 'dart:io';

import 'package:board/src/watch/pc.dart';

const Set<String> _searches = {
  ...{'bfs', 'ugrep', 'find', 'grep', 'egrep', 'fgrep', 'rg'},
};
const double _fast = 4000000; // Bytes per second: 1,000 small reads.
const double _window = 3; // s at least; it ends with the next look.
const Set<String> _ours = {kWalks, kCardsBehind, kSearches};

/// Moves the walks.
class Walks {
  /// Below the slice of the board.
  new(this.pc) : _at = pc.clock;

  /// The PC.
  final Pc pc;

  double _at;
  Map<int, int> _seen = {}; // The bytes each process had read at `_at`.
  Set<int> _busy = {}; // The ones that were fast in the window before.

  /// Moves what walks now. [builds] are all processes of the held builds.
  void look(Set<int> builds) {
    for (final pid in builds) {
      // A build that starts below a moved process goes back to its card.
      if (!const {kWalks, kSearches}.contains(pc.inSlice(pid))) continue;
      final home = _home(pid);
      if (home != null) _move(pid, home);
    }
    final now = pc.clock;
    final passed = now - _at;
    if (passed < _window) return;
    final seen = {
      for (final pid in _pids())
        pid: ?countIn(pc.of(pid, 'io'), 'read_bytes: ', ' '),
    };
    final busy = {
      for (final MapEntry(key: pid, value: read) in seen.entries)
        if (read - (_seen[pid] ?? read) >= _fast * passed) pid,
    };
    for (final pid in busy.intersection(_busy).difference(builds)) {
      final program = pc.program(pid);
      if (program == 'claude') continue;
      _move(pid, _searches.contains(program) ? kSearches : kWalks);
    }
    _at = now;
    _seen = seen;
    _busy = busy;
  }

  List<int> _pids() => [
    for (final group in pc.foldersIn(pc.slice))
      if (!_ours.contains(group)) ...pc.members('${pc.slice}/$group'),
    for (final scope in pc.foldersIn('${pc.manager}/$kTerminals'))
      if (scope.endsWith('.scope'))
        for (final pid in pc.members('${pc.manager}/$kTerminals/$scope'))
          if (_searches.contains(pc.program(pid)) &&
              pc.above(pid).any(pc.isSession))
            pid,
  ];

  /// The group of the nearest process above [pid] that is in another one.
  String? _home(int pid) {
    for (final above in pc.above(pid)) {
      final group = pc.inSlice(above);
      if (!_ours.contains(group)) return group;
    }
    return null;
  }

  void _move(int pid, String group) {
    final folder = '${pc.slice}/$group';
    try {
      if (const {kWalks, kSearches}.contains(group)) {
        Directory(folder).createSync();
      }
      pc.move(pid, folder);
    } on FileSystemException {
      return; // The process is gone, or its card's group.
    }
  }
}

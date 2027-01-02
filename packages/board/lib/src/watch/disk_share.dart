/// The search of one card through many files leaves the disk to the builds.
/// Python: `runner/diskshare.py`.
///
/// Every group of the board's slice may read so much from the disk; those a
/// held build runs in have no limit. Reads only: a write that has to wait can
/// hold the journal of the file system, and then every program waits. What a
/// search read stays in memory and counts for the slice, so the watcher drops
/// it from the groups of the searches and the walks, and from others only when
/// the slice is short of room.
library;

import 'dart:io';
import 'dart:math';

import 'package:board/src/places.dart';
import 'package:board/src/watch/disk.dart';
import 'package:board/src/watch/pc.dart';
import 'package:board/src/watch/walks.dart';
import 'package:python_compat/python_compat.dart';

const String _capped = 'rbps=400000000 riops=10000';
const String _free = 'rbps=max riops=max';
const String _cooling = 'rbps=100000000 riops=2500'; // While the disk is hot.
const String _searches = 'rbps=50000000 riops=2000'; // All of them together.
const String _weight = '1'; // Of 1 to 1000; a card has 100.
const int _keep = 1 << 30; // Bytes of files that stay in memory at least.
const int _room = 4 << 30; // Bytes that the slice keeps free under its cap.

/// Keeps the read limits up to date. It only writes what changed.
class DiskShare {
  /// [root] is on the disk that the builds use.
  new(this.pc, String root) : disk = diskOf(pc, root), _walks = Walks(pc) {
    _heat = Heat(pc, disk);
  }

  /// The PC.
  final Pc pc;

  /// The number of the disk.
  final String? disk;

  final Walks _walks;
  late final Heat _heat;
  final Map<String, String> _set = {}; // Group -> the limit it has.

  String _at(String group, String file) => '${pc.slice}/$group/$file';

  /// Limits every group but those of [builds], all processes of held builds.
  void look(Set<int> builds) {
    if (disk == null || !_isReady()) return;
    _walks.look(builds);
    final free = builds.map(pc.inSlice).nonNulls.toSet()
      ..removeAll({kWalks, kCardsBehind, kSearches});
    final found = pc.foldersIn(pc.slice).toSet();
    _set.removeWhere((name, _) => !found.contains(name));
    final usual = _heat.look() ? _cooling : _capped;
    for (final name in found) {
      final limit = switch (name) {
        kSearches => _searches,
        _ when free.contains(name) => _free,
        _ => usual,
      };
      if (_set[name] == limit) continue;
      try {
        pc.put(_at(name, 'io.max'), '$disk $limit\n');
        if (name == kSearches) pc.put(_at(name, 'io.bfq.weight'), _weight);
      } on FileSystemException {
        continue; // The group is gone.
      }
      _set[name] = limit;
    }
    for (final name in found.intersection({kWalks, kSearches})) {
      _drop(name, _spare(name));
    }
    _makeRoom(found.difference({...free, kWalks, kSearches}));
  }

  /// Drops what the slice lacks under its cap, the fullest group first.
  void _makeRoom(Set<String> names) {
    final cap = int.tryParse(pc.read('${pc.slice}/memory.max').trim());
    final now = int.tryParse(pc.read('${pc.slice}/memory.current').trim());
    if (cap == null || now == null) return; // `max`: no cap.
    var lacks = now + _room - cap;
    if (lacks <= 0) return;
    final spare = {for (final name in names) name: _spare(name)};
    final order = names.toList()
      ..sort((a, b) {
        final bySize = spare[b]!.compareTo(spare[a]!);
        return bySize != 0 ? bySize : compareByCodePoint(a, b);
      });
    for (final name in order) {
      final drop = min(lacks, spare[name]!);
      _drop(name, drop);
      lacks -= drop;
    }
  }

  /// The bytes of files that [group] has in memory beyond what it keeps. A
  /// file that a program has mapped is in use. The count `file` has shared
  /// memory too, which cannot be dropped.
  int _spare(String group) {
    final stat = numbersIn(pc.read(_at(group, 'memory.stat')));
    final held = (stat['active_file'] ?? 0) + (stat['inactive_file'] ?? 0);
    return max(0, held - (stat['file_mapped'] ?? 0) - _keep);
  }

  /// Drops so many bytes of the files of [group] from memory, never its data.
  void _drop(String group, int size) {
    if (size <= 0) return;
    try {
      pc.put(_at(group, 'memory.reclaim'), '$size swappiness=0');
    } on FileSystemException {
      return; // The group is gone, or the kernel found less to drop.
    }
  }

  /// Turns the disk controller on for the groups; false where we may not.
  bool _isReady() {
    final control = '${pc.slice}/cgroup.subtree_control';
    if (!isFile(control)) return false;
    if (wordsOf(pc.read(control)).contains('io')) return true;
    _set.clear(); // The limits went with the controller.
    try {
      pc.put(control, '+io');
    } on FileSystemException {
      return false;
    }
    return true;
  }
}

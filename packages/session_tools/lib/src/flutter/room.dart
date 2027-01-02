/// The memory that a build may use. Python: `room` in `runner/flutter_parts.py`.
library;

import 'dart:io';
import 'dart:math';

/// Tests give the free memory (MB) in this file.
const String kRoomFile = 'TODOIMPL_BUILD_ROOM_FILE';

/// The MB left for a build beside others; empty when it is alone.
const String kShare = 'TODOIMPL_BUILD_SHARE';

const String _groups = '/sys/fs/cgroup';

Map<String, int> _numbers(String path) => {
  for (final line in File(path).readAsLinesSync())
    if (line.split(RegExp(r':?\s+')) case [final name, final number, ...])
      name: int.parse(number),
};

int _number(String path) => int.parse(File(path).readAsStringSync().trim());

/// The MB a build may use: the free memory of the PC, or less under a nearer
/// limit of its group.
int room() {
  if (Platform.environment[kRoomFile] case final file? when file.isNotEmpty) {
    return _number(file);
  }
  var free = _numbers('/proc/meminfo')['MemAvailable']! >> 10;
  final own = File('/proc/self/cgroup')
      .readAsLinesSync()
      .firstWhere((line) => line.startsWith('0::'), orElse: () => '0::/')
      .substring(3);
  final names = own.split('/').where((name) => name.isNotEmpty).toList();
  for (; names.isNotEmpty; names.removeLast()) {
    final at = '$_groups/${names.join('/')}';
    try {
      final cap = _number('$at/memory.max');
      final stat = _numbers('$at/memory.stat');
      final used =
          _number('$at/memory.current') -
          stat['inactive_file']! -
          stat['slab_reclaimable']!;
      free = min(free, (cap - used) >> 20);
    } on FormatException {
      continue; // `max`: no limit here.
    } on FileSystemException {
      continue;
    }
  }
  return free;
}

/// The MB for this build: [room], or its share beside others.
int ownRoom() {
  final share = Platform.environment[kShare] ?? '';
  return min(room(), share.isEmpty ? 1 << 20 : int.parse(share));
}

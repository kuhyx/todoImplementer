/// The places for wide searches. Python: `runner/search.py`.
library;

import 'dart:io';

import 'package:session_tools/src/system.dart';

const int _places = 2;
const String _group = 'todoimpl-search';

/// Writes a note where the session reads it, also when the command drops its
/// errors.
void say(String text) {
  final line = 'board: $text\n';
  final errors = Link('/proc/self/fd/2').targetSync();
  final output = File(Platform.environment['TODOIMPL_ERR'] ?? '');
  if (errors == '/dev/null' && output.existsSync()) {
    output.writeAsStringSync(line, mode: .append);
  } else {
    stderr.write(line);
  }
}

/// Takes one of the places in [folder]; null after [wait].
int? takePlace(String folder, {Duration wait = const Duration(seconds: 40)}) {
  final waited = Stopwatch()..start();
  for (var told = false; ; told = true) {
    for (var at = 0; at < _places; at++) {
      if (takeLock('$folder/search.lock.$at') case final place?) return place;
    }
    if (waited.elapsed >= wait) return null;
    if (!told) {
      say(
        '$_places wide searches run now; this one waits up to '
        '${wait.inSeconds} s. A smaller folder needs no place.',
      );
    }
    sleep(const Duration(milliseconds: 200));
  }
}

/// Goes to the group of the searches, out of the board's slice only.
///
/// That group has the lowest weight and a limit of its own (`diskshare.py`).
void joinGroup() {
  try {
    final own = File('/proc/self/cgroup').readAsStringSync();
    if (!own.contains('/todoimpl.slice/')) return;
    final user = getuid();
    final group = Directory(
      '/sys/fs/cgroup/user.slice/user-$user.slice/user@$user.service/'
      'todoimpl.slice/$_group',
    );
    if (!group.existsSync()) group.createSync();
    File('${group.path}/cgroup.procs').writeAsStringSync('0');
  } on FileSystemException {
    return; // There is no such group here: the search still runs.
  }
}

/// Whether a job only waits. Python: `runner/jobidle.py`.
library;

import 'dart:io';

import 'package:run_hosts/src/proc.dart';

// The names of programs that only wait or look.
const Set<String> _waiters = {
  ...{'bash', 'sh', 'dash', 'zsh', 'sleep', 'grep', 'egrep', 'fgrep', 'pgrep'},
  ...{'pidof', 'tail', 'head', 'cat', 'test', '[', 'timeout', 'true', 'false'},
  ...{'ls', 'stat', 'wc', 'date', 'inotifywait', 'watch'},
};
const String _unit = 'todoimpl-job-';

/// The processes of the unit of this host; empty outside of one.
List<int> _ofUnit() {
  final group = readProc('/proc/self/cgroup')
      .split('\n')
      .where((line) => line.startsWith('0::'))
      .map((line) => line.substring(3).trim())
      .firstOrNull;
  if (group == null || !group.split('/').last.startsWith(_unit)) return [];
  return [
    for (final line in readProc(
      '/sys/fs/cgroup$group/cgroup.procs',
    ).split('\n'))
      ?int.tryParse(line),
  ];
}

/// The names of what runs in the job [root], without this host.
Set<String> jobNames(int root, {bool unit = true}) {
  final ofUnit = unit ? _ofUnit() : const <int>[];
  return {
    for (final id in ofUnit.isEmpty ? [root, ...below(root)] : ofUnit)
      if (id != pid) nameOf(id),
  }..remove('');
}

/// Watches a job that may only wait for so long.
class Idle {
  /// Looks at the size of [output] and at the processes that [names] gives.
  new(this.output, this.limit, this.names);

  /// Where the job writes.
  final String output;

  /// How many seconds it may only wait.
  final double limit;

  /// What runs in it now.
  final Set<String> Function() names;

  final Stopwatch _quiet = Stopwatch()..start();
  final Set<String> _seen = {};
  int _size = -1;

  /// Takes one look; true when the job waited for too long.
  bool get isOver {
    final size = FileStat.statSync(output).size;
    final now = size == _size ? names() : null;
    _size = size;
    if (now == null || !_waiters.containsAll(now)) {
      _quiet.reset();
      _seen.clear();
      return false;
    }
    _seen.addAll(now);
    return _quiet.elapsedMilliseconds > limit * 1000;
  }

  /// The programs that it waited with.
  String get waitedWith =>
      _seen.isEmpty ? 'no process' : (_seen.toList()..sort()).join(', ');
}

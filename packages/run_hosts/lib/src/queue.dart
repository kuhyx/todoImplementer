/// Whether a turn waits in the build queue. Python: `runner/bgwait.py`.
library;

import 'dart:io';

import 'package:run_hosts/src/proc.dart';

const Set<String> _shells = {'bash', 'sh', 'zsh', 'dash'};
final RegExp _number = RegExp(r'^\d+$');
final RegExp _blocked = RegExp(r'-> FLOCK +\S+ +\S+ +(\d+) ');
final RegExp _ticket = RegExp(r'^(\d+) wait \S+ \(.*\) since .+$');

String _link(String path) {
  try {
    return Link(path).targetSync();
  } on FileSystemException {
    return '';
  }
}

/// The open files of the process [id].
List<String> _files(int id) {
  try {
    return [
      for (final file in Directory('/proc/$id/fd').listSync(followLinks: false))
        _link(file.path),
    ];
  } on FileSystemException {
    return const [];
  }
}

List<File> _tickets(String folder) {
  final queue = Directory('$folder/build.queue');
  if (!queue.existsSync()) return const [];
  return [
    for (final file in queue.listSync().whereType<File>())
      if (_number.hasMatch(file.path.split('/').last)) file,
  ];
}

/// The processes that wait for a place at [lock].
Iterable<int> _waiting(String lock) sync* {
  final folder = File(lock).parent;
  if (!folder.existsSync()) return;
  final real = folder.resolveSymbolicLinksSync();
  for (final file in _tickets(real)) {
    final line = _ticket.firstMatch(readProc(file.path).trim());
    if (line != null) yield int.parse(line[1]!);
  }
  final name = RegExp.escape('$real/${lock.split('/').last}');
  final queue = RegExp.escape('$real/build.queue/');
  final place = RegExp('^(?:$name(?:\\.\\d+)?|$queue\\d+)\$');
  for (final line in _blocked.allMatches(readProc('/proc/locks'))) {
    final id = int.parse(line[1]!);
    if (_files(id).any(place.hasMatch)) yield id;
  }
}

/// Whether the process [id] is the card's whose files are in [run].
bool _isOf(String run, int id) {
  final folder = _link('/proc/$id/cwd');
  if (folder == run || folder.startsWith('$run/')) {
    return !folder.startsWith('$run/children/');
  }
  return readProc('/proc/$id/environ')
      .split('\x00')
      .contains('TODOIMPL_BUILD_CARD=${run.split('/').last}');
}

/// Whether the turn [root] of the card in [run] runs a command that waits for
/// a place at [lock].
bool isQueued(int root, String run, String lock) {
  final ours = below(root);
  if (!ours.map(nameOf).any(_shells.contains)) return false;
  return _waiting(lock).any(
    (id) =>
        Directory('/proc/$id').existsSync() &&
        (ours.contains(id) || _isOf(run, id)),
  );
}

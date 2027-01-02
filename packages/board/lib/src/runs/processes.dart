/// The processes that hold a run. Python: `runner/leftbehind.py`,
/// `runner/orphans.py`, `sessions/live.py`.
library;

import 'dart:convert';
import 'dart:io';

import 'package:board/src/files.dart';
import 'package:board/src/places.dart';

const Set<String> _always = {'Xvfb', 'flutter_tester'};
const Set<String> _headless = {
  ...{'chrome', 'chrome-headless-shell', 'chromium', 'godot'},
  ...{'google-chrome', 'headless_shell'},
};
const Set<String> _shells = {'bash', 'sh'};
const Duration _grace = Duration(seconds: 5);
const Duration _poll = Duration(milliseconds: 50);

String? _read(Object id, String name) {
  try {
    final bytes = File('/proc/$id/$name').readAsBytesSync();
    return utf8.decode(bytes, allowMalformed: true);
  } on FileSystemException {
    return null; // It ended, or somebody else started it.
  }
}

/// The parts of a text of /proc that ends each of them with a zero.
List<String>? _words(int id, String name) =>
    _read(id, name)?.replaceFirst(RegExp('\x00+\$'), '').split('\x00');

List<int> _all() => [
  for (final entry in Directory('/proc').listSync(followLinks: false))
    ?int.tryParse(nameOf(entry.path)),
];

/// The fields of the process [id] after its name; its state is the first.
List<String> _stat(int id) {
  final text = _read(id, 'stat') ?? '';
  if (text.isEmpty) return const [];
  return text.substring(text.lastIndexOf(')') + 1).trim().split(' ');
}

/// Whether the process [id] that started at [start] still runs.
bool isAlive(Object? id, Object? start) {
  if (id is! int || start is! String) return false;
  final stat = _stat(id);
  return stat.elementAtOrNull(19) == start && stat.first != 'Z';
}

/// Whether the turn of [run] still runs, or the host of it.
bool hasTurn(String run) {
  final record = readJson('$run/turn.pid');
  return record is Map<String, Object?> &&
      (isAlive(record['pid'], record['start']) ||
          isAlive(record['host_pid'], record['host_start']));
}

/// The folder of each process that we can see.
List<String> liveFolders() {
  final found = <String>[];
  for (final id in _all()) {
    try {
      found.add(Link('/proc/$id/cwd').targetSync());
    } on FileSystemException {
      continue;
    }
  }
  return found;
}

/// The ids of the sessions that run in a terminal now.
Set<String> _sessions(String home) {
  final folder = Directory('$home/.claude/sessions');
  if (!folder.existsSync()) return {};
  final found = <String>{};
  for (final entry in folder.listSync()) {
    if (!entry.path.endsWith('.json')) continue;
    final said = readJson(entry.path);
    if (said is! Map<String, Object?>) continue;
    if (said case {'pid': final int id, 'sessionId': final String session}
        when (said['kind'] ?? 'interactive') == 'interactive') {
      final start = _stat(id).elementAtOrNull(19);
      final wanted = said['procStart'];
      if (start == null || (wanted != null && '$wanted' != start)) continue;
      final words = _words(id, 'cmdline') ?? const [];
      if (words.skip(1).any((word) => word == '-p' || word == '--print')) {
        continue;
      }
      found.add(session);
    }
  }
  return found;
}

bool _hasNoWindow(int id) {
  var words = _words(id, 'cmdline') ?? const [];
  // Chromium writes its command as one text, with spaces.
  if (words.length == 1) words = words.first.split(' ');
  if (words.isEmpty) return false;
  final names = words.take(2).map(nameOf).toList();
  final name = _shells.contains(names.first) && names.length > 1
      ? names[1]
      : names.first;
  return _always.contains(name) ||
      (_headless.contains(name) &&
          words.any((word) => word.startsWith('--headless')));
}

/// The helpers without a window that ended sessions of [card] left running,
/// and all below them.
List<int> helpersOf(String home, String card) {
  final running = _sessions(home);
  final found = <int>[];
  final wanted = 'TODOIMPL_CARD=$card';
  for (final id in _all()) {
    // Nearly no process has it, and a sweep asks each one for each run.
    final text = _read(id, 'environ') ?? '';
    if (!text.contains(wanted)) continue;
    final said = text.split('\x00');
    if (!said.contains(wanted)) continue;
    const name = 'CLAUDE_CODE_SESSION_ID=';
    final session = said
        .where((word) => word.startsWith(name))
        .map((word) => word.substring(name.length))
        .lastOrNull;
    if (session == null || session.isEmpty || running.contains(session)) {
      continue;
    }
    final group = _read(id, 'cgroup')?.trim();
    if (group == null || group.endsWith('.service')) continue;
    if (_hasNoWindow(id)) found.add(id);
  }
  return found.isEmpty ? [] : _withBelow(found);
}

List<int> _withBelow(List<int> roots) {
  final children = <int, List<int>>{};
  for (final id in _all()) {
    final parent = int.tryParse(_stat(id).elementAtOrNull(1) ?? '');
    if (parent != null) (children[parent] ??= []).add(id);
  }
  final found = <int>{};
  final left = [...roots];
  while (left.isNotEmpty) {
    final at = left.removeLast();
    if (found.add(at)) left.addAll(children[at] ?? const []);
  }
  return found.toList()..sort();
}

/// Asks [ids] to end and waits a little for them.
Future<void> stopHelpers(List<int> ids) async {
  var left = ids.where(Process.killPid).toList();
  final clock = Stopwatch()..start();
  while (left.isNotEmpty && clock.elapsed < _grace) {
    await Future<void>.delayed(_poll);
    left = [
      for (final id in left)
        if (_stat(id).firstOrNull case final state? when state != 'Z') id,
    ];
  }
}

/// What a build needs and may still take. Python: `runner/buildroom.py`.
library;

import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:board/src/queue/ticket.dart';

const String _groups = '/sys/fs/cgroup';
const int _parts = 4;
const int _partMb = 2500;
const int _compilerMb = 2000;
const int _testerMb = 650;
const Duration _grows = Duration(seconds: 25);
const Duration _boardGrows = Duration(seconds: 120);
const int _slotsOnly = 99;
const int _pagesPerMb = 256;
final RegExp _tests = RegExp(r'(^|[ /])flutter (.* )?test( |$)');
final RegExp _whole = RegExp(
  r'(^|[ /])(ninja( |$)|cmake .*(--build|vcpkg|VCPKG))',
);
final RegExp _inParts = RegExp(
  '^(?:[^\x00]*/flutter_run\x00parts\x00'
  '|(?:[^\x00]*\x00){0,3}[^\x00]*/flutter_parts\\.py\x00)',
);

String _read(String path) {
  try {
    return utf8.decode(File(path).readAsBytesSync(), allowMalformed: true);
  } on FileSystemException {
    return ''; // The process is gone.
  }
}

List<String> _words(String text) =>
    text.split(RegExp(r'\s+')).where((word) => word.isNotEmpty).toList();

Map<String, int> _numbers(String path) => {
  for (final line in File(path).readAsLinesSync())
    if (line.split(RegExp(r':?\s+')) case [final name, final number, ...])
      name: int.parse(number),
};

/// The MB a build may use in the group [group]: the free memory of the PC, or
/// less under a limit of the group or of one above it.
int roomIn(String group, {String? pinned}) {
  if (pinned != null && pinned.isNotEmpty) {
    return int.parse(File(pinned).readAsStringSync().trim());
  }
  var free = _numbers('/proc/meminfo')['MemAvailable']! >> 10;
  final names = group.split('/').where((name) => name.isNotEmpty).toList();
  for (; names.isNotEmpty; names.removeLast()) {
    final at = '$_groups/${names.join('/')}';
    int number(String name) =>
        int.parse(File('$at/$name').readAsStringSync().trim());
    try {
      final cap = number('memory.max');
      final stat = _numbers('$at/memory.stat');
      final idle = stat['inactive_file']! + stat['slab_reclaimable']!;
      free = min(free, (cap - number('memory.current') + idle) >> 20);
    } on FormatException {
      continue; // `max`: no limit here.
    } on FileSystemException {
      continue;
    }
  }
  return free;
}

/// The group that holds the builds of all cards.
String boardGroup() {
  final own = _read('/proc/self/cgroup').split('0::').last;
  return '${own.split('.service/').first}.service/todoimpl.slice';
}

/// The own MB of [root] and all below it, and its test runs in parts.
(int, int) _took(int root) {
  var pages = 0;
  var runs = 0;
  final left = [root];
  while (left.isNotEmpty) {
    final at = '/proc/${left.removeLast()}';
    if (_words(_read('$at/statm')) case [_, final all, final shared, ...]) {
      pages += int.parse(all) - int.parse(shared);
    }
    final kids = <int>[];
    try {
      for (final task in Directory('$at/task').listSync(followLinks: false)) {
        kids.addAll(_words(_read('${task.path}/children')).map(int.parse));
      }
    } on FileSystemException {
      // It ended meanwhile.
    }
    if (kids.isNotEmpty && _inParts.hasMatch(_read('$at/cmdline'))) {
      runs = kids.length;
    }
    left.addAll(kids);
  }
  return (pages ~/ _pagesPerMb, runs);
}

bool _isSuite(String command) =>
    _tests.hasMatch(command) && !command.contains('_test.dart');

/// Whether a build fills every CPU, so that it goes with no other.
bool isWhole(Ticket build) =>
    _whole.hasMatch(build.command) &&
    !_read('/proc/${build.pid}/cgroup').contains('/capped-');

/// How many builds may run at once with all of [live] among them.
int most(String base, Iterable<Ticket> live) {
  final said = _words(_read('$base/build.most'));
  final until = int.tryParse(said.firstOrNull ?? '') ?? 0;
  final all = int.tryParse(said.elementAtOrNull(1) ?? '');
  final now = DateTime.now().millisecondsSinceEpoch ~/ 1000;
  if (until < now || all == null) return _slotsOnly;
  final each = {
    for (final word in said.skip(2))
      if (word.split('=') case [final name, final count])
        name: int.parse(count),
  };
  return [
    all,
    // 1: the board has not seen it yet.
    for (final build in live)
      each['${'${build.number}'.padLeft(12, '0')}:${build.pid}'] ?? 1,
  ].reduce(min);
}

/// The MB that a new build needs free beside others.
int needs(String command) => _isSuite(command) ? 5000 : 3000;

/// The MB that a live build or a waiter may still take.
int grows(Ticket build) {
  final most = _isSuite(build.command) ? 8000 : 3000;
  if (build.state == 'wait') return most;
  final now = DateTime.now();
  bool isNew(Duration age) =>
      build.since.compareTo(stamp(now.subtract(age))) > 0;
  if (build.isBoard) return isNew(_boardGrows) ? most : 0;
  final (used, runs) = _took(build.pid);
  if (isNew(_grows)) return max(0, most - used);
  return max(0, switch (runs) {
    0 => 3000 - used,
    1 => _compilerMb + _parts * _testerMb - used,
    _ => runs * _partMb - used,
  });
}

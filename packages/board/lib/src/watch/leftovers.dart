/// The temp folders that a killed `flutter test` leaves. Python:
/// `runner/disktmp.py`.
library;

import 'dart:convert';
import 'dart:io';
import 'dart:isolate';
import 'dart:math';

import 'package:board/src/places.dart';

/// A folder written to this recently may be between two of its processes.
const double kGrace = 900;

/// A folder this old goes even while a hung process still names it.
const double kStale = 6 * 3600;

const String _onDisk = 'flutter_tools.';
const String _inRam = 'todoimpl-test.'; // Then the process of the run.

List<FileSystemEntity> _entries(String folder) {
  try {
    return Directory(folder).listSync(followLinks: false);
  } on FileSystemException {
    return const [];
  }
}

/// The folders in [root] with a name that starts with [prefix].
List<String> _named(String root, String prefix) => [
  for (final entry in _entries(root))
    if (entry is Directory && nameOf(entry.path).startsWith(prefix)) entry.path,
];

/// When something in [folder] was last written. A link counts by its folder.
double _newest(String folder) {
  var newest = FileStat.statSync(folder).modified.microsecondsSinceEpoch / 1e6;
  for (final entry in _entries(folder)) {
    if (entry is Link) continue;
    final time = entry is Directory
        ? _newest(entry.path)
        : entry.statSync().modified.microsecondsSinceEpoch / 1e6;
    newest = max(newest, time);
  }
  return newest;
}

/// Every path that the process in [folder] names.
Iterable<String> _paths(String folder) sync* {
  String read(String name) => utf8.decode(
    File('$folder/$name').readAsBytesSync(),
    allowMalformed: true,
  );
  yield read('cmdline');
  yield Link('$folder/cwd').targetSync();
  for (final file in Directory('$folder/fd').listSync(followLinks: false)) {
    try {
      yield Link(file.path).targetSync();
    } on FileSystemException {
      continue; // Closed since.
    }
  }
  yield read('maps');
}

/// The names of the folders in [root] with [prefix] that a process names.
Set<String> _inUse(String root, String prefix, String proc) {
  final start = RegExp.escape('$root/');
  final found = RegExp('$start(${RegExp.escape(prefix)}[^/\\s\\x00]*)');
  final names = <String>{};
  for (final entry in _entries(proc)) {
    if (int.tryParse(nameOf(entry.path)) == null) continue;
    try {
      for (final path in _paths(entry.path)) {
        names.addAll(found.allMatches(path).map((match) => match[1]!));
      }
    } on FileSystemException {
      continue; // It ended, or it is not ours to read.
    }
  }
  return names;
}

int _remove(List<String> folders) {
  for (final folder in folders) {
    try {
      Directory(folder).deleteSync(recursive: true);
    } on FileSystemException {
      continue; // The next sweep tries again.
    }
  }
  return folders.length;
}

/// Removes the dead folders of test runs in [root]; returns how many.
int sweepDisk(String root, double now, {String proc = '/proc'}) {
  final ages = {
    for (final folder in _named(root, _onDisk)) folder: now - _newest(folder),
  }..removeWhere((_, age) => age <= kGrace);
  final users = ages.values.any((age) => age <= kStale)
      ? _inUse(root, _onDisk, proc)
      : const <String>{};
  return _remove([
    for (final MapEntry(key: folder, value: age) in ages.entries)
      if (age > kStale || !users.contains(nameOf(folder))) folder,
  ]);
}

/// Removes the folders in the RAM whose run is gone; returns how many.
int sweepRam(String root, {String proc = '/proc'}) {
  final dead = [
    for (final folder in _named(root, _inRam))
      if (!Directory('$proc/${nameOf(folder).split('.')[1]}').existsSync())
        folder,
  ];
  if (dead.isEmpty) return 0;
  final users = _inUse(root, _inRam, proc);
  return _remove([
    for (final folder in dead)
      if (!users.contains(nameOf(folder))) folder,
  ]);
}

/// Sweeps the [disk] (if any) and the [ram] beside the looks at the builds.
Future<void> sweepBoth(
  String? disk,
  double now, {
  String ram = '/dev/shm',
  String proc = '/proc',
}) => Isolate.run(() {
  if (disk != null) sweepDisk(disk, now, proc: proc);
  sweepRam(ram, proc: proc);
});

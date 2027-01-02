/// What the parts of one run share out: the files and the build dirs.
library;

import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:session_tools/src/flutter/pick.dart';
import 'package:session_tools/src/system.dart';

// What a `runAsync` call weighs beside the size of its file: a widget test only
// waits in real time there. Measured in four suites (2026-12-24).
const int _waitBytes = 2000;

/// Deals the [files] into [parts] that take about as long as each other, each
/// part in path order.
List<List<String>> deal(List<String> files, int parts) {
  final weights = <String, int>{};
  for (final file in files) {
    final text = File(file).readAsStringSync();
    weights[file] =
        text.runes.length + _waitBytes * 'runAsync('.allMatches(text).length;
  }
  final dealt = List.generate(parts, (_) => <String>[]);
  final loads = List.filled(parts, 0);
  final heaviest = [...files]
    ..sort((a, b) {
      final order = weights[b]! - weights[a]!;
      return order == 0 ? comparePaths(a, b) : order;
    });
  for (final file in heaviest) {
    final least = loads.indexOf(loads.reduce(min));
    dealt[least].add(file);
    loads[least] += weights[file]!;
  }
  return [for (final part in dealt) part..sort(comparePaths)];
}

/// A build dir that no other run of this package uses, and the file of its
/// lock.
typedef Build = ({int number, int lock});

/// Takes [count] build dirs, for as long as this program lives.
///
/// Two runs that shared one wrote their compiled tests to the same file.
List<Build> claim(int count) {
  Directory('build').createSync();
  final mine = <Build>[];
  for (var number = 0; mine.length < count; number++) {
    if (number > 999) throw const FileSystemException('no lock', 'build');
    if (takeLock('build/part$number.lock') case final lock?) {
      mine.add((number: number, lock: lock));
    }
  }
  return mine;
}

/// The folder of build dir [number]; 0 is the usual one.
String folderOf(int number) => number == 0 ? 'build' : 'build/part$number';

/// What the environment needs for build dir [number]: flutter's own settings
/// with that folder in them.
Map<String, String> settings(int number) {
  if (number == 0) return const {};
  final own = Platform.environment['XDG_CONFIG_HOME'] ?? '';
  final home = Platform.environment['HOME'] ?? '/';
  final config = own.isEmpty ? '$home/.config/flutter' : own;
  var had = const <String, Object?>{};
  try {
    final read = jsonDecode(File('$config/settings').readAsStringSync());
    if (read is Map<String, Object?>) had = read;
  } on Exception {
    // flutter has no settings here.
  }
  final folder = folderOf(number);
  File('$folder/settings')
    ..createSync(recursive: true)
    ..writeAsStringSync(jsonEncode({...had, 'build-dir': folder}));
  return {'XDG_CONFIG_HOME': '${Directory.current.path}/$folder'};
}

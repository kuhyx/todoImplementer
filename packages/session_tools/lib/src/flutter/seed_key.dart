/// The name of a seed (`warm.dart`). Python gives the same names: `_key` in
/// `runner/flutter_warm.py`.
library;

import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:path/path.dart' as p;
import 'package:session_tools/src/flutter/view.dart';

// Options that change the program.
const List<String> _compiled = [
  ...['--dart-define', '-D', '--flavor', '--enable-experiment'],
];

// flutter writes what it needs in `build` anew for each run.
const Set<String> _pruned = {'build', '.git', 'node_modules'};

/// The JSON of Python: a space after each comma.
String _json(Object? value) => value is List<Object?>
    ? '[${value.map(_json).join(', ')}]'
    : jsonEncode(value);

/// The [packages] that a seed was made from, as text.
String packageList(Map<String, String> packages) => _json([
  for (final name in packages.keys.toList()..sort()) [name, packages[name]],
]);

/// The name of this run's seed, and the folders whose files may change in
/// place; null when that is not clear.
({String name, List<String> folders})? seedKey(
  List<String> options, {
  required bool isFast,
}) {
  final Object? config;
  final String pubspec;
  try {
    config = jsonDecode(
      File('.dart_tool/package_config.json').readAsStringSync(),
    );
    pubspec = File('pubspec.yaml').readAsStringSync();
  } on Exception {
    return null;
  }
  if (config case {
    'pubCache': final String cache,
    'flutterRoot': final String flutter,
    'packages': final List<Object?> packages,
  }) {
    final version = config['flutterVersion'];
    final that = [
      for (final (at, word) in options.indexed)
        if (_compiled.any(word.startsWith))
          '$word ${options.elementAtOrNull(at + 1) ?? ''}',
    ];
    List<String?> lines(String names) => [
      for (final line in RegExp(
        '^(?:$names):.*\$',
        multiLine: true,
      ).allMatches(pubspec))
        line[0],
    ];
    if (isFast) {
      return (
        name: _digest(['faster', lines('name'), that, version]),
        folders: [],
      );
    }
    final fixed = [
      for (final at in [cache, flutter])
        '${at.replaceFirst(RegExp(r'/+$'), '')}/',
    ];
    final roots = <String, String>{};
    for (final package in packages) {
      if (package case {
        'name': final String name,
        'rootUri': final String at,
      }) {
        roots[name] = at;
      } else {
        return null;
      }
    }
    final kept = [
      for (final name in roots.keys.toList()..sort())
        if (fixed.any(roots[name]!.startsWith)) [name, roots[name]],
    ];
    return (
      name: _digest([true, lines('name|version'), that, version, kept]),
      folders: [
        '.',
        for (final root in roots.values)
          if (!fixed.any(root.startsWith)) p.join('.dart_tool', pathOf(root)),
      ],
    );
  }
  return null;
}

String _digest(List<Object?> parts) =>
    '${sha256.convert(utf8.encode(_json(parts)))}'.substring(0, 20);

/// When the Dart file under [folders] that is oldest was written.
DateTime oldest(List<String> folders) {
  var found = DateTime.now();
  void walk(Directory folder) {
    for (final entry in folder.listSync(followLinks: false)) {
      if (entry is Directory) {
        if (!_pruned.contains(p.basename(entry.path))) walk(entry);
      } else if (entry.path.endsWith('.dart')) {
        final stat = entry.statSync();
        if (stat.type != .notFound && stat.modified.isBefore(found)) {
          found = stat.modified;
        }
      }
    }
  }

  final tops = folders
      .map(Directory.new)
      .where((folder) => folder.existsSync())
      .map((folder) => folder.resolveSymbolicLinksSync());
  tops.toSet().map(Directory.new).forEach(walk);
  return found;
}

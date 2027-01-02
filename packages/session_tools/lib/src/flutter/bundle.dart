/// The one test file that a run of a package compiles: it calls the `main()`
/// of every test file. Python: `runner/flutter_bundle.py`.
library;

import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:path/path.dart' as p;

// What another file's call of `main()` would lose: the annotations of a file,
// and the goldens beside it. Every bundle runs in the `vm`.
final RegExp _alone = RegExp(
  r'''^@(?:TestOn(?!\(\s*['"]vm['"]\s*\))|Skip|Tags|Timeout|OnPlatform|Retry)\b|matchesGoldenFile''',
  multiLine: true,
);

// The binding of flutter_test answers every HTTP request with 400.
final RegExp _binding = RegExp(r'\btestWidgets\(|\bensureInitialized\(');
final RegExp _near = RegExp(
  r'''^import\s+['"](?!\w+:)([^'"]+)['"]''',
  multiLine: true,
);

// The first widget test sets that for all files after it. So a file without one
// gets the network back (562f5735).
const String _ownNetwork = '''

void ownNetwork(String file, void Function() tests) => group(file, () {
  final fake = HttpOverrides.current;
  HttpOverrides.global = null;
  tests();
  HttpOverrides.global = fake;
  HttpOverrides? before;
  setUpAll(() {
    before = HttpOverrides.current;
    HttpOverrides.global = null;
  });
  tearDownAll(() => HttpOverrides.global = before);
});
''';

/// The `flutter_test_config.dart` that flutter runs [file] in: the nearest one
/// above it.
String? _config(String file) {
  for (var folder = p.dirname(file); ; folder = p.dirname(folder)) {
    final config = p.normalize(p.join(folder, 'flutter_test_config.dart'));
    if (File(config).existsSync()) return config;
    if (folder == p.dirname(folder)) return null;
  }
}

/// Whether [file], or a file beside it that it imports, uses the binding of
/// flutter_test.
bool _binds(String file, [Set<String>? before]) {
  final seen = (before ?? {})..add(file);
  final String text;
  try {
    text = File(file).readAsStringSync();
  } on FileSystemException {
    return true; // A generated import: leave the file as it is.
  }
  return _binding.hasMatch(text) ||
      _near
          .allMatches(text)
          .map((found) => p.normalize(p.join(p.dirname(file), found[1])))
          .any((other) => !seen.contains(other) && _binds(other, seen));
}

bool _isAlone(String file) => _alone.hasMatch(File(file).readAsStringSync());

/// The [files] that can share a program, by the config they run in, and the
/// others. The biggest set comes first.
({List<List<String>> sets, List<String> apart}) sortOut(List<String> files) {
  final byConfig = <String?, List<String>>{};
  for (final file in files) {
    if (!_isAlone(file)) {
      byConfig.putIfAbsent(_config(file), () => []).add(file);
    }
  }
  final sets = byConfig.values.where((found) => found.length > 1).toList();
  final order = {for (final (at, found) in sets.indexed) found: at};
  sets.sort((a, b) {
    final bigger = b.length - a.length;
    return bigger != 0 ? bigger : order[a]! - order[b]!;
  });
  final together = sets.expand((found) => found).toSet();
  return (
    sets: sets,
    apart: [
      for (final file in files)
        if (!together.contains(file)) file,
    ],
  );
}

/// Writes the test file that runs all [files] as one program, and returns its
/// path; null when one of them must run on its own.
String? bundle(List<String> files) {
  final configs = files.map(_config).toSet();
  if (files.length < 2 || configs.length > 1 || files.any(_isAlone)) {
    return null;
  }
  final digest = sha256.convert(utf8.encode(files.join('\n')));
  final where = 'build/bundle/${'$digest'.substring(0, 12)}';
  String from(String path) => p.relative(path, from: where);
  final config = configs.single;
  final hasBinding = config != null && _binds(config);
  final own = {
    for (final file in files)
      if (!hasBinding && !_binds(file)) file,
  };
  // No file fakes the network, or each one does.
  final isMixed = own.isNotEmpty && own.length < files.length;
  final lines = [
    if (isMixed) "import 'dart:io';",
    "import 'package:flutter_test/flutter_test.dart';",
    for (final (at, file) in files.indexed) "import '${from(file)}' as t$at;",
    // flutter looks for it above the generated file, where there is none.
    if (config != null) "import '${from(config)}' as config;",
    '',
    if (config == null)
      'void main() {'
    else
      'Future<void> main() => config.testExecutable(() {',
    for (final (at, file) in files.indexed)
      if (isMixed && own.contains(file))
        "  ownNetwork('$file', t$at.main);"
      else
        "  group('$file', t$at.main);",
    if (config == null) '}' else '});',
    if (isMixed) _ownNetwork else '',
  ];
  final file = File('$where/all_test.dart')
    ..createSync(recursive: true)
    ..writeAsStringSync(lines.join('\n'));
  return file.path;
}

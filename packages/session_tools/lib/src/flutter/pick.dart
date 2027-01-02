/// Which test files the words of a `flutter test` mean.
/// Python: `runner/flutter_pick.py`.
library;

import 'dart:io';

// The next word is the value of these, so `--name test` is no path.
const Set<String> _valued = {
  ...{'--name', '--plain-name', '--tags', '-t', '--exclude-tags', '-x'},
  ...{'--timeout', '--reporter', '-r', '--concurrency', '-j'},
  ...{'--dart-define', '-D', '--dart-define-from-file', '--flavor'},
  ...{'--test-randomize-ordering-seed', '--coverage-path'},
  '--coverage-package',
};

// What these write or pick cannot be put together from parts.
const List<String> _whole = [
  ...['--file-reporter', '--total-shards', '--shard-index', '--machine'],
  ...['--update-goldens', '--help', '-h', '--platform', '-d', '--device-id'],
  ...['--start-paused', '--enable-vmservice'],
];
final RegExp _webOnly = RegExp(
  r'''^@TestOn\(\s*['"](?:browser|chrome|firefox|safari|js|node)['"]\s*\)''',
  multiLine: true,
);

/// The test files of a run.
typedef Picked = ({
  /// The words without the paths.
  List<String> options,

  /// The files, in the order of their folders.
  List<String> files,

  /// Whether files that need a browser were left out.
  bool leftOut,
});

/// Compares two paths folder by folder.
int comparePaths(String one, String two) {
  final (a, b) = (one.split('/'), two.split('/'));
  for (var at = 0; at < a.length && at < b.length; at++) {
    final order = a[at].compareTo(b[at]);
    if (order != 0) return order;
  }
  return a.length - b.length;
}

/// Without `.` and doubled slashes.
String _plain(String path) {
  final parts = path.split('/').where((part) => part != '' && part != '.');
  final joined = parts.join('/');
  if (path.startsWith('/')) return '/$joined';
  return joined.isEmpty ? '.' : joined;
}

/// The test files at or below [path].
Iterable<String> _testsIn(String path) {
  final folder = Directory(path);
  if (!folder.existsSync()) return [path];
  return folder
      .listSync(recursive: true, followLinks: false)
      .map((entry) => _plain(entry.path))
      .where((name) => name.endsWith('_test.dart'));
}

/// Reads the [words] after `flutter test`; null when the run must stay whole.
Picked? pick(List<String> words) {
  final options = <String>[];
  final paths = <String>[];
  var before = '';
  for (final word in words) {
    final reports =
        (word.endsWith('json') || word.endsWith('github')) &&
        '$before $word'.contains('-r');
    if (reports || _whole.any(word.startsWith)) return null;
    if (word.startsWith('-') || _valued.contains(before)) {
      options.add(word);
    } else if (!word.startsWith('integration_test') &&
        FileSystemEntity.typeSync(word) != .notFound) {
      paths.add(_plain(word));
    } else {
      // `a_test.dart?line=3`, a pattern, a typo: flutter knows better.
      return null;
    }
    before = word;
  }
  if (paths.isEmpty && Directory('test').existsSync()) paths.add('test');
  final found = {for (final path in paths) ..._testsIn(path)};
  // The `dart:ui_web` import of a browser file breaks the one compile.
  final files = [
    for (final file in found)
      if (!_webOnly.hasMatch(File(file).readAsStringSync())) file,
  ]..sort(comparePaths);
  return (options: options, files: files, leftOut: files.length < found.length);
}

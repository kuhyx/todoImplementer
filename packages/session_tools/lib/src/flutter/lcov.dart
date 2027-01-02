/// The coverage of a run that ran in parts. Python: `runner/flutter_lcov.py`.
library;

import 'dart:io';

/// The file that a coverage run with these [options] writes.
String coveragePath(List<String> options) {
  const name = '--coverage-path';
  var path = 'coverage/lcov.info';
  for (final (at, word) in options.indexed) {
    if (word == name) path = options.elementAtOrNull(at + 1) ?? '';
    if (word.startsWith('$name=')) path = word.substring(name.length + 1);
  }
  return path;
}

/// Writes one file with all lines of [parts], their hits added up, to [path].
void addUp(Iterable<String> parts, String path) {
  final hits = <String, Map<int, int>>{};
  for (final part in parts) {
    var lines = <int, int>{};
    for (final record in File(part).readAsLinesSync()) {
      if (record.startsWith('SF:')) {
        lines = hits.putIfAbsent(record.substring(3), () => {});
      } else if (record.startsWith('DA:')) {
        final [line, count, ...] = record.substring(3).split(',');
        final more = int.parse(count);
        lines.update(
          int.parse(line),
          (had) => had + more,
          ifAbsent: () => more,
        );
      }
    }
  }
  final out = StringBuffer();
  for (final MapEntry(key: source, value: lines) in hits.entries) {
    out.writeln('SF:$source');
    for (final line in lines.keys.toList()..sort()) {
      out.writeln('DA:$line,${lines[line]}');
    }
    out
      ..writeln('LF:${lines.length}')
      ..writeln('LH:${lines.values.where((count) => count > 0).length}')
      ..writeln('end_of_record');
  }
  File(path)
    ..createSync(recursive: true)
    ..writeAsStringSync('$out');
}

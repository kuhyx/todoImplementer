/// Files that the server reads while a host writes them.
library;

import 'dart:io';

import 'package:python_compat/python_compat.dart';

/// Writes [data] to [path]: a reader sees the old file or the whole new one.
void writeJson(String path, Map<String, Object?> data) {
  final slash = path.lastIndexOf('/') + 1;
  final part = File(
    '${path.substring(0, slash)}.${path.substring(slash)}.$pid.tmp',
  );
  final text = pythonJsonEncode(data, indent: 2, sortKeys: true);
  part
    ..writeAsStringSync('$text\n', flush: true)
    ..renameSync(path);
}

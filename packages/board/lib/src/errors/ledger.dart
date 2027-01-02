/// What the board knows of each app error: `app-errors.json`.
library;

import 'package:board/src/files.dart';
import 'package:python_compat/python_compat.dart';

String _file(String root) => '$root/app-errors.json';

/// Each error by its `app:signature`; empty when the file cannot be read.
Map<String, Map<String, Object?>> loadErrors(String root) {
  final data = readJson(_file(root));
  return {
    if (data is Map<String, Object?>)
      for (final MapEntry(:key, :value) in data.entries)
        if (value is Map<String, Object?>) key: value,
  };
}

/// Moves the open tickets of [keys] to `shipped`: [commit] has their fix.
void markShipped(
  String root,
  Iterable<String> keys,
  String commit,
  double now,
) {
  final data = loadErrors(root);
  for (final key in keys) {
    if (data[key] case final entry? when entry['state'] == 'ticket') {
      data[key] = {
        ...entry,
        'state': 'shipped',
        'commit': commit,
        'shipped_at': now,
      };
    }
  }
  final text = pythonJsonEncode(data, indent: 1, sortKeys: true);
  writeText(_file(root), '$text\n');
}

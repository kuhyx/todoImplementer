/// What the board knows of each app error: `app-errors.json`.
library;

import 'package:board/src/files.dart';
import 'package:python_compat/python_compat.dart';

/// What the file says of one error.
typedef Entry = Map<String, Object?>;

String _file(String root) => '$root/app-errors.json';

/// Each error by its `app:signature`; empty when the file cannot be read.
Map<String, Entry> loadErrors(String root) {
  final data = readJson(_file(root));
  return {
    if (data is Map<String, Object?>)
      for (final MapEntry(:key, :value) in data.entries)
        if (value is Map<String, Object?>) key: value,
  };
}

/// Changes the file. The server and its programs write it: one at a time.
void _change(String root, void Function(Map<String, Entry> data) change) =>
    locked('$root/app-errors.lock', () {
      final data = loadErrors(root);
      change(data);
      final text = pythonJsonEncode(data, indent: 1, sortKeys: true);
      writeText(_file(root), '$text\n');
    });

/// Writes [fields] over what the file says of [key].
void putError(String root, String key, Entry fields) =>
    _change(root, (data) => data[key] = {...?data[key], ...fields});

/// Forgets [key].
void dropError(String root, String key) =>
    _change(root, (data) => data.remove(key));

/// Moves the open tickets of [keys] to `shipped`: [commit] has their fix.
void markShipped(
  String root,
  Iterable<String> keys,
  String commit,
  double now,
) => _change(root, (data) {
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
});

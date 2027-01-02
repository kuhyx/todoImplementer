/// What /proc says about the processes of this computer.
library;

import 'dart:convert';
import 'dart:io';

/// The text of a file of /proc; empty when the process is gone.
String readProc(String path) {
  try {
    return utf8.decode(File(path).readAsBytesSync(), allowMalformed: true);
  } on FileSystemException {
    return '';
  }
}

/// The fields of `/proc/ID/stat` after the name; the state is the first.
List<String> _stat(int id) {
  final stat = readProc('/proc/$id/stat');
  return stat.substring(stat.lastIndexOf(')') + 1).trim().split(' ');
}

/// When the process [id] started, in clock ticks; null when it is gone.
String? startOf(int id) => _stat(id).elementAtOrNull(19);

/// The name of the program that [id] runs; empty when it is gone.
String nameOf(int id) => readProc('/proc/$id/comm').trim();

/// All that runs below [root], without [root].
List<int> below(int root) {
  final children = <int, List<int>>{};
  for (final entry in Directory('/proc').listSync(followLinks: false)) {
    final id = int.tryParse(entry.path.split('/').last);
    if (id == null) continue;
    final parent = int.tryParse(_stat(id).elementAtOrNull(1) ?? '');
    if (parent != null) (children[parent] ??= []).add(id);
  }
  final found = [root];
  for (var at = 0; at < found.length; at++) {
    found.addAll(children[found[at]] ?? const []);
  }
  return found.sublist(1);
}

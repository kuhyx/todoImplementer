/// The processes that started a hook.
library;

import 'dart:io';

/// The processes of the machine, as the folder [root] shows them.
class Processes {
  /// The live ones, seen from this process.
  const new({this.root = '/proc', this.self});

  /// Where they are.
  final String root;

  /// The process of the hook; null is this one.
  final int? self;

  String _stat(int id) {
    try {
      return File('$root/$id/stat').readAsStringSync().trim();
    } on FileSystemException {
      return '';
    }
  }

  // The state and the parent come after the name, which may hold brackets.
  int _parent(int id) {
    final stat = _stat(id);
    final fields = stat.substring(stat.lastIndexOf(')') + 1).trim().split(' ');
    return fields.length < 2 ? 0 : int.parse(fields[1]);
  }

  /// The ones above this process, the nearest first.
  List<({int id, String name})> get above {
    final found = <({int id, String name})>[];
    for (var at = _parent(self ?? pid); at > 1; at = _parent(at)) {
      final stat = _stat(at);
      final end = stat.lastIndexOf(')');
      if (end < 0) break;
      found.add((id: at, name: stat.substring(stat.indexOf('(') + 1, end)));
    }
    return found;
  }
}

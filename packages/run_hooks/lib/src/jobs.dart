/// A turn that ends over a job of its own is told once to use `run_job`.
/// Python: `runner/hooks/stop_bg.py`.
library;

import 'dart:io';

import 'package:run_hooks/src/hook.dart';
import 'package:run_hooks/src/reasons.dart';

const Set<String> _shells = {'bash', 'sh', 'zsh', 'dash'};

/// The processes of the machine, as the folder [root] shows them.
class Processes {
  /// The live ones, seen from this process.
  const new({this.root = '/proc', this.self});

  /// Where they are.
  final String root;

  /// The process of the hook; null is this one.
  final int? self;

  int get _self => self ?? pid;

  String _read(String path) {
    try {
      return File('$root/$path').readAsStringSync().trim();
    } on FileSystemException {
      return '';
    }
  }

  String _name(int id) => _read('$id/comm');

  // The state and the parent come after the name, which may hold brackets.
  int _parent(int id) {
    final stat = _read('$id/stat');
    final fields = stat.substring(stat.lastIndexOf(')') + 1).trim().split(' ');
    return fields.length < 2 ? 0 : int.parse(fields[1]);
  }

  /// The ones above this process, the nearest first.
  List<({int id, String name})> get above {
    final found = <({int id, String name})>[];
    for (var at = _parent(_self); at > 1; at = _parent(at)) {
      final stat = _read('$at/stat');
      final end = stat.lastIndexOf(')');
      if (end < 0) break;
      found.add((id: at, name: stat.substring(stat.indexOf('(') + 1, end)));
    }
    return found;
  }

  List<String> _tasks(int id) {
    try {
      return [
        for (final task in Directory('$root/$id/task').listSync())
          task.uri.pathSegments.lastWhere((part) => part != ''),
      ];
    } on FileSystemException {
      return const [];
    }
  }

  List<int> _children(int id) => [
    for (final task in _tasks(id))
      for (final child in _read('$id/task/$task/children').split(' '))
        if (child.isNotEmpty) int.parse(child),
  ];

  /// The one of Claude: the nearest above the hook that is no shell.
  int get _claude {
    var at = _parent(_self);
    while (at > 1 && _shells.contains(_name(at))) {
      at = _parent(at);
    }
    return at > 1 ? at : 0;
  }

  /// Whether a shell runs below Claude that is not the one of the hook.
  bool get hasJob {
    final own = {_self, _parent(_self)};
    final claude = _claude;
    final left = claude == 0 ? <int>[] : _children(claude);
    while (left.isNotEmpty) {
      final at = left.removeLast();
      if (!own.contains(at) && _shells.contains(_name(at))) return true;
      left.addAll(_children(at));
    }
    return false;
  }
}

/// Blocks the first end of a turn while a job of it runs in [processes].
Json? stopVerdict(Json data, Processes processes) {
  if (data['stop_hook_active'] == true || !processes.hasJob) return null;
  return {'decision': 'block', 'reason': kJobRuns};
}

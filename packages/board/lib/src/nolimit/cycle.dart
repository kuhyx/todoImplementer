/// What the runner remembers, `nolimit.json`: the repos that this cycle
/// visited, and the last result. Python: `nolimit/status.py`.
library;

import 'package:board/src/files.dart';
import 'package:board/src/nolimit/checkouts.dart';
import 'package:board/src/nolimit/visit_steps.dart';
import 'package:board/src/places.dart';
import 'package:python_compat/python_compat.dart';

/// The cycle over the repos, in the order of their names.
class Cycle {
  /// With the environment [env].
  const new(this.env);

  /// The environment.
  final Map<String, String> env;

  String get _path => '${runRoot(env)}/nolimit.json';

  Map<String, Object?> _load() => switch (readJson(_path)) {
    final Map<String, Object?> seen => seen,
    _ => {},
  };

  void _save(Map<String, Object?> data) =>
      writeText(_path, '${pythonJsonEncode(data, sortKeys: true)}\n');

  List<String> _visited() => switch (_load()['cycle']) {
    final List<Object?> names => names.whereType<String>().toList(),
    _ => const [],
  };

  /// The next of [repos]; after the last a new cycle starts with the first.
  Checkout? next(List<Checkout> repos) {
    final visited = _visited().toSet();
    final left = repos.where((repo) => !visited.contains(repo.name));
    if (left.isNotEmpty || repos.isEmpty) return left.firstOrNull;
    _save({..._load(), 'cycle': <String>[]});
    return repos.first;
  }

  /// Keeps what the visit of [repo] gave.
  void finish(String repo, Outcome outcome, DateTime now) => _save({
    ..._load(),
    'cycle': [..._visited().where((name) => name != repo), repo],
    'last': {'repo': repo, 'result': outcome.name, 'at': secondsOf(now)},
  });

  /// Keeps the [report] of the chore [name].
  void finishChore(String name, Map<String, Object?> report, DateTime now) {
    final data = _load();
    _save({
      ...data,
      'chores': {
        if (data['chores'] case final Map<String, Object?> chores) ...chores,
        name: {'at': secondsOf(now), 'report': report},
      },
    });
  }
}

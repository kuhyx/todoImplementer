/// Which repos take no more work: archived on GitHub, or deleted there.
library;

import 'dart:io';

import 'package:board/src/files.dart';
import 'package:board/src/process.dart';
import 'package:python_compat/python_compat.dart';

const String _owner = 'kuhyx/';

/// How long an answer holds, in seconds.
const double _holds = 6 * 3600;

/// When a question without an answer is asked again, in seconds.
const double _again = 600;

/// What GitHub says, kept in `archived-repos.json`.
///
/// Each run is a new process, so the answers are on the disk. Without an
/// answer the last one counts; without any the repo is alive, so no ticket is
/// lost when the network is down.
class ArchivedRepos {
  /// Keeps its answers in [root].
  new(this.root, this.env, {required this.now});

  /// The folder of the board.
  final String root;

  /// The environment of `gh`.
  final Map<String, String> env;

  /// The time, in seconds.
  final double now;

  late final Map<String, Object?> _kept = switch (readJson(_file)) {
    final Map<String, Object?> kept => kept,
    _ => {},
  };

  String get _file => '$root/archived-repos.json';

  /// Whether [repo] takes no more work.
  Future<bool> has(String repo) async {
    final name = repo.toLowerCase();
    if (name.startsWith(_owner)) {
      final listed = await _answer('$_owner*', _list);
      if (listed is Map<String, Object?>) {
        if (listed[name] case final bool isArchived) return isArchived;
      }
    }
    return await _answer(name, () => _one(name)) == true;
  }

  Future<Object?> _answer(String name, Future<Object?> Function() ask) async {
    final kept = switch (_kept[name]) {
      final Map<String, Object?> kept => kept,
      _ => const <String, Object?>{},
    };
    bool isYoung(String field, double limit) =>
        now - (pythonFloatOf(kept[field]) ?? double.negativeInfinity) <= limit;
    if (isYoung('answered', _holds) || isYoung('asked', _again)) {
      return kept['said'];
    }
    final said = await ask();
    _kept[name] = {
      ...kept,
      'asked': now,
      if (said != null) ...{'answered': now, 'said': said},
    };
    writeJson(_file, _kept, durable: false);
    return said ?? kept['said'];
  }

  Future<Done?> _gh(List<String> words) async {
    try {
      const limit = Duration(seconds: 30);
      return await capture(['gh', ...words], env: env, limit: limit);
    } on ProcessException {
      return null;
    }
  }

  Future<Object?> _list() async {
    final done = await _gh([
      ...['repo', 'list', 'kuhyx', '--limit', '1000'],
      ...['--json', 'nameWithOwner,isArchived'],
    ]);
    if (done?.code != 0) return null;
    final Object? rows;
    try {
      rows = pythonJsonDecode(done!.out);
    } on FormatException {
      return null;
    }
    if (rows is! List<Object?>) return null;
    return <String, Object?>{
      for (final row in rows)
        if (row case {
          'nameWithOwner': final String name,
          'isArchived': final bool isArchived,
        })
          name.toLowerCase(): isArchived,
    };
  }

  /// A repo that was moved into another one and deleted is not found.
  Future<Object?> _one(String repo) async {
    final done = await _gh(['api', 'repos/$repo', '--jq', '.archived']);
    if (done == null) return null;
    if (done.code != 0) return done.err.contains('HTTP 404') ? true : null;
    return switch (pythonStrip(done.out)) {
      'true' => true,
      'false' => false,
      _ => null,
    };
  }
}

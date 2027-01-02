/// Where the errors of the apps come from: each file in `app-errors/`.
library;

import 'dart:io';

import 'package:board/src/errors/record.dart';
import 'package:board/src/files.dart';
import 'package:board/src/places.dart';
import 'package:board/src/process.dart';
import 'package:board/src/repos.dart';
import 'package:board/src/text.dart';
import 'package:python_compat/python_compat.dart';

/// The kind of what was slow only because the computer was full.
const String overloadKind = 'pc.overload';
const String _board = 'todoimplementer';
const String _overload =
    "the PC was too full: builds took over 60 s, or an app's window froze, "
    'only because of other work on it';

/// What `app-errors resolve` says of an error that it never had. The reports
/// of the board itself are such errors.
const String _unknown = 'app-errors: unknown error';

/// The apps whose build number is the number of their commits.
const Set<String> _countBuilds = {'kartka'};
const Duration _limit = Duration(seconds: 120);

/// The open and the fixed errors of every file in the folder.
class Sources {
  /// Below the state folder that [env] names; [warn] gets each bad file.
  const new(this.env, {required this.warn});

  /// The environment.
  final Map<String, String> env;

  /// Gets one line for each problem.
  final void Function(String line) warn;

  String get _folder => '${stateRoot(env)}/app-errors';

  /// Every valid record; the overload of the computer is one record.
  List<AppError> read() {
    final folder = Directory(_folder);
    if (!folder.existsSync()) return const [];
    final files = [
      for (final file in folder.listSync())
        if (file.path.endsWith('.json')) file.path,
    ]..sort();
    return _folded([for (final file in files) ..._recordsIn(file)]);
  }

  Iterable<AppError> _recordsIn(String file) {
    if (readJson(file) case {
      'version': 1,
      'errors': final List<Object?> found,
    }) {
      return found.map(AppError.parse).nonNulls;
    }
    warn('$file: not a version 1 error report, skipped');
    return const [];
  }

  /// Tells the source of [app] that the error is fixed.
  ///
  /// True when there is no source to tell.
  Future<bool> resolve(String app, String signature) async {
    if (!isFile('$_folder/$app.json')) return true;
    final done = await _run(['app-errors', 'resolve', app, signature]);
    return done != null && (done.code == 0 || done.err.contains(_unknown));
  }

  /// The build of [app] that holds [commit]; 0 when nobody can tell.
  Future<int> buildOf(String app, String repo, String commit) async {
    final clone = Repos(env).cloneOf(repo);
    if (clone == null || !_countBuilds.contains(app)) return 0;
    final done = await _run([
      ...['git', '-C', clone, 'rev-list', '--count', commit],
    ]);
    if (done == null || done.code != 0) return 0;
    return int.tryParse(pythonStrip(done.out)) ?? 0;
  }

  Future<Done?> _run(List<String> command) async {
    try {
      return await capture(command, env: env, limit: _limit);
    } on ProcessException catch (error) {
      if (error.executable != 'app-errors') warn('$error');
      // A computer without the tool has nothing to tell.
      return const Done(0);
    }
  }
}

/// [found] with every overload added up in one record of the board.
List<AppError> _folded(List<AppError> found) {
  final full = [
    for (final one in found)
      if (one.kind == overloadKind) one,
  ];
  if (full.isEmpty) return found;
  // The sources write the zone and the fraction of a second in two ways.
  String at(String time) => cut(time, 19);
  final newest = full.reduce(
    (a, b) => at(b.lastSeen).compareTo(at(a.lastSeen)) > 0 ? b : a,
  );
  final first = full.reduce(
    (a, b) => at(b.firstSeen).compareTo(at(a.firstSeen)) < 0 ? b : a,
  );
  final detail = newest.detail;
  return [
    for (final one in found)
      if (one.kind != overloadKind) one,
    AppError(
      app: _board,
      repo: 'kuhyx/todoImplementer',
      signature: 'pc-overloaded',
      kind: overloadKind,
      message: _overload,
      count: full.fold(0, (sum, one) => sum + one.count),
      firstSeen: first.firstSeen,
      lastSeen: newest.lastSeen,
      detail: newest.app == _board
          ? detail
          : 'last: ${newest.app}, ${detail ?? newest.message}',
      isOpen: full.any((one) => one.isOpen),
    ),
  ];
}

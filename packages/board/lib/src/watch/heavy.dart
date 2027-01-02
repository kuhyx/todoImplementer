/// Builds that hold a slot for over 60 s become tickets.
/// Python: `runner/heavybuild.py`.
///
/// Only a build that would take that long with the PC to itself is its repo's
/// problem. One that was slow because other work took the CPU, the memory or
/// the disk counts in one record of the board. Each of both sorts is a line in
/// `heavy-builds.jsonl` in the run root.
library;

import 'dart:io';

import 'package:board/src/files.dart';
import 'package:board/src/git.dart';
import 'package:board/src/places.dart';
import 'package:board/src/queue/ticket.dart';
import 'package:board/src/repos.dart';
import 'package:board/src/watch/meter.dart';
import 'package:python_compat/python_compat.dart';

/// The seconds a build may hold a slot before it is heavy.
const double kHeavy = 60;
const double _others = 1; // s: what other work must cost to get the blame.
const Duration _limit = Duration(seconds: 5);
const String _report = 'heavy-builds.json';
const String _log = 'heavy-builds.jsonl';
const Set<String> _steps = {'run', 'exec'}; // The step is the next word.
final RegExp _github = pythonRegExp(
  r'^(?:https://(?:[^@/\s]+@)?github\.com/|ssh://git@github\.com/'
  r'|git@github\.com:)([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?$',
);

/// The name of a command in its record: `heavy-<tool>-<step>`. The step is the
/// word after `run` or `exec`, else the first plain word, else a flag.
String signatureOf(String command) {
  final words = pythonStrip(command).split(RegExp(r'\s+'));
  final tool = words.first.isEmpty ? 'build' : nameOf(words.first);
  final plain = [
    for (final word in words.skip(1))
      if (!word.startsWith('-') && !word.contains('/') && !word.contains('='))
        word,
  ];
  // One at the end has no step after it.
  final at = plain.indexWhere(_steps.contains);
  final skipped = at < plain.length - 1 ? at + 1 : 0;
  final flags = [
    for (final word in words.skip(1))
      if (word.startsWith('--') && !word.contains('='))
        word.replaceFirst(RegExp('^-+'), ''),
  ];
  final step = plain.skip(skipped).firstOrNull ?? flags.lastOrNull ?? '';
  return ['heavy', tool, step].where((part) => part.isNotEmpty).join('-');
}

/// How long [build] held its slot at [now]; 0 when its time does not parse.
double heldFor(Ticket build, double now) {
  final since = DateTime.tryParse(build.since);
  return since == null ? 0 : now - since.millisecondsSinceEpoch / 1000;
}

/// Whether a build over [kHeavy] is slow by itself. One of 60.1 s that needs
/// 60.0 s with the PC to itself lost nothing to others.
bool isOwnFault(Meter meter) =>
    meter.alone >= kHeavy || meter.wall - meter.alone < _others;

String _iso(double at) {
  final time = DateTime.fromMicrosecondsSinceEpoch(
    (at * 1e6).round(),
    isUtc: true,
  );
  return '${time.toIso8601String().substring(0, 19)}+00:00';
}

/// [value] with one digit after the point.
double tenths(double value) => double.parse(pythonFixed(value, 1));

/// Writes down the heavy builds.
class HeavyBuilds {
  /// Below the folders that [env] names.
  new(this.env) : _root = runRoot(env), _repos = Repos(env);

  /// The environment.
  final Map<String, String> env;
  final String _root;
  final Repos _repos;

  /// The repo of a run folder of [card], also of one below an umbrella.
  String? repoOf(String card) {
    if (card == '?') return null;
    final umbrella = '$_root/${card.split('-').first}-0/children/$card';
    for (final run in ['$_root/$card', umbrella]) {
      if (readJson('$run/state.json') case {'repo': final String repo}
          when repo.contains('/')) {
        return repo;
      }
    }
    return null;
  }

  /// What git says in [folder]; null when it fails.
  Future<String?> git(String folder, List<String> words) async {
    try {
      final done = await runGit(
        '/',
        ['-C', folder, ...words],
        env: env,
        check: false,
        limit: _limit,
      );
      return done.code == 0 ? pythonStrip(done.out) : null;
    } on GitError {
      return null;
    } on ProcessException {
      return null;
    }
  }

  /// The repo of the checkout [folder]; null outside one, and when the board
  /// has no clone of it. A card builds other repos too. One that lives on this
  /// PC only has no origin: it has the name of its clone.
  Future<String?> repoIn(String folder) async {
    final url = await git(folder, ['remote', 'get-url', 'origin']);
    if (url != null) {
      final repo = _github.firstMatch(url)?.group(1);
      return repo != null && _repos.cloneOf(repo) != null ? repo : null;
    }
    final shared = await git(folder, [
      ...['rev-parse', '--path-format=absolute', '--git-common-dir'],
    ]);
    if (shared == null) return null;
    final clone = folderOf(shared);
    final repo = 'kuhyx/${nameOf(clone)}';
    return _repos.cloneOf(repo) == clone ? repo : null;
  }

  void _count(
    String app,
    String repo,
    String signature,
    double now, {
    required String kind,
    required String message,
    required String detail,
  }) {
    final path = '${stateRoot(env)}/app-errors/$_report';
    final errors = <Object?>[
      if (readJson(path) case {'errors': final List<Object?> known}) ...known,
    ];
    var record = <String, Object?>{};
    for (final one in errors) {
      if (one is Map<String, Object?> &&
          one['app'] == app &&
          one['signature'] == signature) {
        record = one;
        break;
      }
    }
    if (record.isEmpty) {
      record = {
        'app': app,
        'repo': repo,
        'signature': signature,
        'kind': kind,
        'count': 0,
        'build': 0,
        'message': message,
        'first_seen': _iso(now),
      };
      errors.add(record);
    }
    record
      ..['count'] = (record['count']! as int) + 1
      ..['last_seen'] = _iso(now)
      ..['detail'] = detail
      ..['open'] = true;
    final text = pythonJsonEncode({'version': 1, 'errors': errors}, indent: 2);
    writeText(path, '$text\n');
  }

  /// Counts one more heavy run of [build] against its [repo].
  void file(Ticket build, String repo, double now, Meter meter) {
    final app = nameOf(repo)
        .toLowerCase()
        .replaceAll(RegExp('[^a-z0-9_-]+'), '-')
        .replaceAll(RegExp(r'^-+|-+$'), '');
    final held = pythonFixed(heldFor(build, now), 0);
    _count(
      app.isEmpty ? 'repo' : app,
      repo,
      signatureOf(build.command),
      now,
      kind: 'perf.heavybuild',
      message:
          'a build held a build slot for over 60 s (${build.command}); '
          'make it finish under 60 s',
      detail:
          'card ${build.card} held a slot $held s (${meter.text}): '
          '${build.command}',
    );
  }

  /// Counts a build that was slow only because the PC was full.
  void overload(Ticket build, String repo, double now, Meter meter) => _count(
    'todoimplementer',
    'kuhyx/todoImplementer',
    'pc-overloaded',
    now,
    kind: 'pc.overload',
    message:
        'the PC was too full: builds took over 60 s, or an '
        "app's window froze, only because of other work on it",
    detail:
        'last: $repo, card ${build.card}, ${pythonFixed(meter.wall, 0)} s '
        '(${meter.text}): ${build.command}',
  );

  /// Adds the line of a build that ended.
  void note(Ticket build, String? repo, Meter meter) {
    final throttled = meter.throttled;
    final load = meter.load;
    final line = pythonJsonEncode({
      'at': _iso(meter.last),
      'card': build.card,
      'repo': repo,
      'verdict': isOwnFault(meter) ? 'slow' : 'overload',
      'wall_s': tenths(meter.wall),
      'alone_s': tenths(meter.alone),
      'cpu_s': tenths(meter.cpu),
      'waited_s': tenths(meter.waited),
      'stalled_s': tenths(meter.stalled),
      'disk_s': tenths(meter.disk),
      'unknown_s': tenths(meter.unknown),
      'throttled': throttled == null
          ? null
          : double.parse(pythonFixed(throttled, 3)),
      'load': load == null ? null : tenths(load),
      'command': build.command,
    });
    appendLine('$_root/$_log', line);
  }
}

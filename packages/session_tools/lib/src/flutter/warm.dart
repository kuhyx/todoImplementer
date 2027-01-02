/// Starts a big `flutter test` from the packages that an earlier green run
/// compiled. Python: `runner/flutter_warm.py`.
///
/// A seed is the compiled program of a run. flutter tells its compiler to start
/// from `<build dir>/<hash>.cache.dill.track.dill`, and goes on without it when
/// there is none. So this keeps one per package and set of pub packages
/// (1b05a45d). `DOCS-turns-builds-speed.md` tells the rest.
library;

import 'dart:io';

import 'package:path/path.dart' as p;
import 'package:session_tools/src/flutter/runs.dart';
import 'package:session_tools/src/flutter/seed_key.dart';
import 'package:session_tools/src/flutter/testers.dart';
import 'package:session_tools/src/flutter/view.dart';

// Seeds, by last use, about 110 MB each. A repo has one per mode and version
// (dc295de0).
const int _kept = 24;
const Duration _day = Duration(days: 1);
const String _listed = 'packages';
const String _flag = '--initialize-from-dill';
const String _tests = '$kSpawner/child_test_isolate_spawner.dill';
const String _starter = '$kSpawner/root_test_isolate_spawner.dill';
const String _ownSeed = 'starter';

// A program this much bigger than the seed is the next one: a run of a few
// files made the last one.
const double _grown = 1.02;

const String _crashed =
    'Compilation failed|Unhandled exception|compiler '
    '(?:has )?(?:crashed|terminated|exited)';
final RegExp _broken = RegExp('$_crashed|\\.dart:\\d+:\\d+: Error: ');

// A seed for every worktree must outlive the type error of one: it holds none
// of that worktree's files unread.
final RegExp _brokenFast = RegExp(_crashed);

// The end of a run whose program ran: tests passed, and some failed.
final RegExp _ran = RegExp(r'\+[1-9]\d*(?: ~\d+)? -\d+: Some tests failed\.');

/// The seed of one run in parts: put down before it, looked up while it
/// compiles, kept after it.
class Seeds {
  /// Puts the seed, if there is one, into each of the [builds]. The [runs] get
  /// their flutters later.
  ///
  /// The [view] is what the flutters of a faster run see. Without one such a
  /// run compiles everything. The seeds are below [folder].
  new(
    String folder,
    this._builds,
    List<String> options,
    this._runs, {
    required bool isFast,
    View? view,
  }) : _isFast = isFast,
       _view = view {
    final key = seedKey(options, isFast: isFast);
    if (key == null || (isFast && view == null)) return;
    final home = _home = '$folder/flutter-seeds/${key.name}';
    final seed = _seedsIn(home).firstOrNull;
    if (seed == null) return;
    try {
      final now = _began.subtract(const Duration(seconds: 1));
      final limit = isFast
          ? now
          : oldest(key.folders).subtract(const Duration(seconds: 1));
      final made = File(seed).lastModifiedSync();
      final when = made.isBefore(limit) ? made : limit;
      Process.runSync('/usr/bin/touch', [home]);
      final name = p.basename(seed);
      for (final build in _builds) {
        _copy(seed, '${_at(build)}/$name', when);
      }
      final own = '$home/$_ownSeed';
      if (_builds.length == 1 && File(own).existsSync()) {
        final copy = '${_builds.single}/$_ownSeed';
        _copy(own, copy, when);
        second = (copy: copy, place: '${_at(_builds.single)}/$name');
      }
    } on FileSystemException {
      // Another run dropped it, or the disk is full: compile everything.
      _clear();
    }
  }

  final DateTime _began = DateTime.now();
  final List<String> _builds;
  final List<Run> _runs;
  final bool _isFast;
  final View? _view;
  final List<String> _put = [];
  String? _home;
  String _name = '';

  /// The seed of flutter's own program, and where it must be.
  ({String copy, String place})? second;

  String _at(String build) => _isFast ? build : '$build/test_cache/$build';

  void _copy(String from, String to, DateTime when) {
    final isKept = p.dirname(to) == _home;
    if (!isKept && File(to).existsSync()) return; // flutter's own
    final half = File(p.setExtension(to, '.$pid'))
      ..parent.createSync(recursive: true);
    try {
      File(from).copySync(half.path);
      half
        ..setLastModifiedSync(when)
        ..renameSync(to);
    } finally {
      if (half.existsSync()) half.deleteSync();
    }
    if (!isKept) _put.add(to);
  }

  /// Takes back the copies of this run. flutter may have written its own.
  void _clear() {
    for (final file in _put.map(File.new)) {
      if (file.existsSync() && file.lastModifiedSync().isBefore(_began)) {
        file.deleteSync();
      }
    }
  }

  /// Looks for the compilers of this run until one names its seed.
  Future<void> look() async {
    // A `flutter run` looks in `build`, where the first part has its seed too.
    final ours = _builds.skip(_isFast ? 1 : 0).map(_at).toSet();
    while (_home != null && _runs.any((run) => run.code == null)) {
      await Future<void>.delayed(const Duration(milliseconds: 500));
      for (final entry in Directory('/proc').listSync(followLinks: false)) {
        if (int.tryParse(p.basename(entry.path)) == null) continue;
        final List<String> words;
        try {
          words = readLoose('${entry.path}/cmdline').split('\x00');
          if (!words.contains(_flag) || !_isOurs(entry.path)) continue;
        } on FileSystemException {
          continue; // It ended, or it is another user's.
        }
        final seed = words[words.indexOf(_flag) + 1];
        if (_view != null || ours.contains(p.relative(p.dirname(seed)))) {
          _name = p.basename(seed);
          return;
        }
      }
    }
  }

  bool _isOurs(String process) {
    String link(String path) => Link(path).targetSync();
    if (_view == null) return link('$process/cwd') == Directory.current.path;
    // In a view every worktree is the same folder: the mounts tell them apart.
    final space = link('$process/ns/mnt');
    return space != link('/proc/self/ns/mnt') &&
        _runs.any(
          (run) => run.code == null && link('/proc/${run.pid}/ns/mnt') == space,
        );
  }

  /// Whether [made] is the next seed: there is none, or the one of a faster run
  /// has aged or lacks something.
  bool _isDue(String home, String made) {
    final kept = File('$home/$_name');
    final view = _view;
    if (!kept.existsSync() || view == null) return !kept.existsSync();
    final listed = File('$home/$_listed');
    return !listed.existsSync() ||
        listed.readAsStringSync() != packageList(view.packages) ||
        (_builds.length == 1 && !File('$home/$_ownSeed').existsSync()) ||
        kept.lastModifiedSync().isBefore(_began.subtract(_day)) ||
        File(made).lengthSync() > kept.lengthSync() * _grown;
  }

  /// Keeps the program of a run as the next seed, and drops the seed of a run
  /// that did not compile.
  ///
  /// Tests may fail in a run with a view. An app with one such test would else
  /// compile everything on every call.
  void finish(List<int> codes, List<String> texts) {
    final home = _home;
    if (home == null) return;
    final isGreen = codes.every((code) => code == 0);
    final broken = _view == null ? _broken : _brokenFast;
    try {
      if (!isGreen && texts.any(broken.hasMatch)) {
        if (Directory(home).existsSync()) _drop(home);
      } else if (_name.isNotEmpty && (isGreen || _hasRun(texts))) {
        _keep(home);
      }
      _clear();
    } on FileSystemException {
      // A full disk: the tests are done. The next run compiles everything.
      return;
    }
  }

  bool _hasRun(List<String> texts) =>
      _view != null && texts.any(_ran.hasMatch) && !texts.any(_broken.hasMatch);

  void _keep(String home) {
    final made = [
      for (final build in _builds)
        if (_isFast) '$build/$_tests' else '${_at(build)}/$_name',
    ].where((path) => File(path).existsSync()).toList();
    if (made.isEmpty) return;
    final sizes = {for (final path in made) path: File(path).lengthSync()};
    final biggest = made.reduce((a, b) => sizes[b]! > sizes[a]! ? b : a);
    if (!_isDue(home, biggest)) return;
    final old = _seedsIn(home).where((path) => p.basename(path) != _name);
    _copy(biggest, '$home/$_name', _began);
    if (_view case final view?) {
      File('$home/$_listed').writeAsStringSync(packageList(view.packages));
      if (_builds.length == 1) {
        _copy('${_builds.single}/$_starter', '$home/$_ownSeed', _began);
      }
    }
    for (final path in old) {
      File(path).deleteSync();
    }
    final homes = [
      for (final entry in Directory(home).parent.listSync())
        (path: entry.path, used: entry.statSync().modified),
    ]..sort((a, b) => b.used.compareTo(a.used));
    for (final unused in homes.skip(_kept)) {
      _drop(unused.path);
    }
  }
}

List<String> _seedsIn(String home) => [
  if (Directory(home).existsSync())
    for (final entry in Directory(home).listSync())
      if (entry.path.endsWith('.dill')) entry.path,
];

void _drop(String home) => Directory(home).deleteSync(recursive: true);

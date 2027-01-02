/// How many builds may run at once beside each build, so that none goes over
/// 60 s for the others. Python: `runner/company.py`.
///
/// Three builds at once each take 29 % longer than one alone, two with a half
/// of the processor each 5 %. A build of 40 s has room for that, one of 55 s
/// has not. So the board remembers how long each build would take alone. What a
/// held build ran so far counts like a past run.
///
/// The file `build.most` tells the queue: until when it is good, how many the
/// PC holds, and then `TICKET:PID=MOST` for each ticket. Without a fresh file
/// the queue goes by its slots and the memory alone.
library;

import 'dart:io';
import 'dart:math';

import 'package:board/src/files.dart';
import 'package:board/src/queue/room.dart';
import 'package:board/src/queue/ticket.dart';
import 'package:board/src/text.dart';
import 'package:board/src/watch/halves.dart';
import 'package:board/src/watch/heavy.dart';
import 'package:board/src/watch/meter.dart';
import 'package:board/src/watch/pc.dart';
import 'package:board/src/watch/use.dart';
import 'package:board/src/watch/waits.dart';
import 'package:python_compat/python_compat.dart';

const int _unknown = 2; // For a build that nobody has timed yet.
const List<(double, int)> _steps = [(45, kMany), (53, 2)]; // s alone, company.
const List<(double, int)> _gameSteps = [(45, 2)]; // A game has half the cores.
const double _light = 1; // CPUs: a long build that uses fewer slows nobody.
const String _times = 'build-times.json';
const String _most = 'build.most';
const int _runs = 5; // Of each build; the slowest counts.
const double _shortest = 10; // s: a run that ended sooner failed.
const double _blind = 5; // s nobody measured: such a run says too little.
const int _builds = 500;
const int _fresh = 60; // s the file is good for: longer than a restart.
const int _cut = 120; // A command of this length was cut.
final RegExp _file = pythonRegExp(r'[/\\]|\.\w+$');
final RegExp _digits = RegExp(r'^[0-9]+$');

/// What [command] builds, the same for each run: no paths, files, numbers or
/// values of flags.
String kindOf(String command) {
  var words = wordsOf(command);
  if (lengthOf(command) >= _cut) words = words.sublist(0, words.length - 1);
  return [
    if (words.isNotEmpty) words.first.split('/').last,
    for (final word in words.skip(1))
      if (word.startsWith('-'))
        word.split('=').first
      else if (!_file.hasMatch(word) && !_digits.hasMatch(word))
        word,
  ].join(' ');
}

/// Writes the file that the queue goes by, and remembers the builds.
class Company {
  /// [root] is the run root, on the disk that the builds use.
  new(this.pc, this.root, this._heavy, {required String? disk})
    : _use = PcUse(pc, disk, most: _said(root)) {
    if (readJson('$root/$_times') case final Map<String, Object?> known) {
      for (final MapEntry(:key, :value) in known.entries) {
        if (value is! List<Object?>) continue;
        _past[key] = [
          for (final time in value)
            if (time is num) time.toDouble(),
        ];
      }
    }
  }

  /// The PC.
  final Pc pc;

  /// The run root.
  final String root;
  final HeavyBuilds _heavy;
  final PcUse _use;
  final Map<String, List<double>> _past = {};
  Map<(int, int), String?> _names = {};

  /// How many builds the PC held when the board last said so.
  static int _said(String root) {
    try {
      final words = wordsOf(File('$root/$_most').readAsStringSync());
      final most = int.tryParse(words.elementAtOrNull(1) ?? '');
      return most == null ? kMany : most.clamp(1, kMany);
    } on FileSystemException {
      return kMany;
    }
  }

  /// The name that a build is remembered by: its repo, folder and kind. Outside
  /// a repo the folder alone names it. Null when it is gone.
  Future<String?> _nameOf(Ticket build) async {
    final here = '${pc.proc}/${build.pid}/cwd';
    final repo = await _heavy.repoIn(here);
    if (repo == null) {
      final folder = folderOfPid(pc, build.pid);
      return folder == null ? null : '$folder ${kindOf(build.command)}';
    }
    final inside = await _heavy.git(here, ['rev-parse', '--show-prefix']);
    return '$repo/${inside ?? ''} ${kindOf(build.command)}';
  }

  /// Says for each of the [live] tickets how many builds may run with it.
  /// [builds] are the CPU seconds of the held ones, [ran] how each did so far.
  Future<void> look(
    List<Ticket> live,
    Map<(int, int), double> builds,
    Map<(int, int), Meter> ran,
  ) async {
    final free = allowedOf(pc);
    // Only a game of kuhy's takes cores from the builds.
    final isGame = free.isNotEmpty && free.count < cpuNamesOf(pc).length;
    final now = pc.now;
    _names = {
      for (final build in live)
        (build.number, build.pid): _names.containsKey((build.number, build.pid))
            ? _names[(build.number, build.pid)]
            : await _nameOf(build),
    };
    final words = [
      pythonFixed(now + _fresh, 0),
      '${_use.look(now, builds)}',
      for (final build in live)
        _lineOf(build, _mostFor(build, ran[(build.number, build.pid)], isGame)),
    ];
    writeText('$root/$_most', '${words.join(' ')}\n', durable: false);
  }

  static String _lineOf(Ticket build, int most) =>
      '${'${build.number}'.padLeft(12, '0')}:${build.pid}=$most';

  int _mostFor(Ticket build, Meter? ran, bool isGame) {
    if (isWhole(build)) return 1;
    final steps = isGame ? _gameSteps : _steps;
    final runs = _past[_names[(build.number, build.pid)] ?? ''] ?? const [];
    final soFar = ran?.alone ?? 0;
    if (ran != null && soFar >= steps.last.$1) {
      return ran.cpu < _light * soFar ? _unknown : 1;
    }
    final longest = runs.fold(soFar, max);
    final most = steps
        .where((step) => longest < step.$1)
        .map((step) => step.$2)
        .firstOrNull;
    if (runs.isNotEmpty) return most ?? 1;
    return min(isGame ? 1 : _unknown, most ?? 1);
  }

  /// Remembers how long a build that ended would have taken alone.
  void ended(Ticket build, Meter meter) {
    final name = _names[(build.number, build.pid)];
    if (name == null || meter.wall < _shortest || meter.unknown > _blind) {
      return;
    }
    final runs = [...?_past.remove(name), tenths(meter.alone)];
    _past.keys
        .take(max(0, _past.length + 1 - _builds))
        .toList()
        .forEach(_past.remove);
    _past[name] = runs.sublist(max(0, runs.length - _runs)); // The newest last.
    final text = pythonJsonEncode(_past, indent: 1);
    writeText('$root/$_times', '$text\n', durable: false);
  }
}

import 'dart:async';
import 'dart:io';

import 'package:board/src/flock.dart';
import 'package:board/src/places.dart';
import 'package:board/src/watch/behind.dart';
import 'package:board/src/watch/company.dart';
import 'package:board/src/watch/disk_share.dart';
import 'package:board/src/watch/halves.dart';
import 'package:board/src/watch/heavy.dart';
import 'package:board/src/watch/leftovers.dart';
import 'package:board/src/watch/pc.dart';
import 'package:board/src/watch/watcher.dart';
import 'package:python_compat/python_compat.dart';

const Duration _step = Duration(seconds: 2); // Between two looks.
const int _ticks = 5; // Each so many looks, it may cut a build.
const int _sweep = 150; // Each so many looks, dead temp folders go: 5 minutes.

/// Where this program is on the disk. A newer build of it moves the old one.
String _ownPath() => Link('/proc/self/exe').targetSync();

/// The PC; a test names a folder with a `proc` and a `sys` of its own.
Pc _pcOf(Map<String, String> env) => switch (env['TODOIMPL_PC']) {
  null || '' => Pc(),
  final given => Pc(proc: '$given/proc', system: '$given/sys'),
};

/// Where the test runs keep files in the RAM; a test names a PC of its own.
String _ramOf(Map<String, String> env) => switch (env['TODOIMPL_PC']) {
  null || '' => '/dev/shm',
  final given => '$given/shm',
};

/// `watch_builds` watches the builds that hold a slot of the queue until its
/// stdin ends: the server that started it holds the other end. It also ends
/// when a newer build of it took its place. For each build that lost its slot
/// it prints a line `{"card": ..., "text": ...}`. It also removes the temp
/// folders of killed test runs.
Future<void> main(List<String> words) async {
  if (words.isNotEmpty) {
    stderr.writeln('usage: watch_builds < PIPE');
    exitCode = 2;
    return;
  }
  final env = Platform.environment;
  final root = runRoot(env);
  final own = _ownPath();
  var isOver = false;
  final over = stdin.drain<void>().whenComplete(() => isOver = true);
  void warn(String line) => stderr.writeln('watch_builds: $line');

  // The one of a server that stopped may still look.
  Directory(root).createSync(recursive: true);
  final alone = Flock('$root/watch-builds.lock', create: true);
  while (!alone.tryLock()) {
    if (isOver) return;
    await Future<void>.delayed(kPoll);
  }

  final pc = _pcOf(env);
  final heavy = HeavyBuilds(env);
  final disk = DiskShare(pc, root);
  final watcher = Watcher(
    pc,
    buildRoot(env),
    heavy: heavy,
    tell: (card, text) =>
        stdout.writeln(pythonJsonEncode({'card': card, 'text': text})),
    warn: warn,
    halves: Halves(pc),
    disk: disk,
    company: Company(pc, root, heavy, disk: disk.disk),
    behind: Behind(pc),
  );
  final temp = diskTemp(env);
  var isSweeping = false;
  Future<void> sweep() async {
    if (isSweeping) return;
    isSweeping = true;
    try {
      await sweepBoth(temp, pc.now, ram: _ramOf(env), proc: pc.proc);
    } on Object catch (error) {
      warn('the temp folders stay: $error');
    } finally {
      isSweeping = false;
    }
  }

  unawaited(sweep());
  for (var look = 1; !isOver && _ownPath() == own; look++) {
    if (look % _sweep == 0) unawaited(sweep());
    try {
      await (look % _ticks == 0 ? watcher.tick() : watcher.measure());
    } on Object catch (error, trace) {
      // One bad look must not leave the builds without a watcher.
      warn('a look failed: $error\n$trace');
    }
    await Future.any([over, Future<void>.delayed(_step)]);
  }
  await stdout.flush();
  exit(0); // A read of stdin may still wait.
}

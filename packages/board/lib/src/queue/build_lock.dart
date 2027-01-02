/// A few builds at a time on this computer. Python: `runner/buildlock.py`.
library;

import 'dart:io';

import 'package:board/src/files.dart';
import 'package:board/src/flock.dart';
import 'package:board/src/places.dart';
import 'package:board/src/queue/build_queue.dart';
import 'package:board/src/queue/room.dart';
import 'package:board/src/queue/ticket.dart';

/// Set for a program below a held lock: it waits for nothing.
const String kHeldName = 'TODOIMPL_BUILD_LOCK_HELD';
const int _slots = 3;
const String _light = 'light.lock';

/// The lock that the builds of all cards share.
class BuildLock {
  /// With the `TODOIMPL_*` names of [env].
  const new(this.env);

  /// The environment.
  final Map<String, String> env;

  /// The folder of the lock, the queue and the shims.
  String get base => switch (env['TODOIMPL_BUILD_ROOT']) {
    null || '' => runRoot(env),
    final given => given,
  };

  /// How many builds may run at once.
  int get slots => switch (int.tryParse(env['TODOIMPL_BUILD_SLOTS'] ?? '')) {
    null => _slots,
    < 1 => 1,
    final given => given,
  };

  bool get _isHeld => env[kHeldName] == '1';

  /// Runs [work] as a build of [card], in the order of the queue. A wait is
  /// one line in the file [output].
  Future<T> held<T>(
    String card,
    String command,
    String output,
    Future<T> Function() work,
  ) async {
    if (_isHeld) return await work();
    var hasSaid = false;
    void wait(int ahead) {
      if (hasSaid) return;
      hasSaid = true;
      final who = holders();
      final by = who.isEmpty ? 'another build' : who;
      _say(output, 'waiting for build lock held by $by; $ahead ahead');
    }

    return await queued(
      base,
      card,
      command,
      onWait: wait,
      slots: slots,
      room: () => roomIn(boardGroup(), pinned: env['TODOIMPL_BUILD_ROOM_FILE']),
      work: (mark) async {
        final slot = await _slot(wait);
        try {
          return await _named(slot.path, card, command, () {
            mark();
            return work();
          });
        } finally {
          slot.close();
        }
      },
    );
  }

  /// Runs [work] as the one light check of this computer.
  Future<T> light<T>(
    String card,
    String command,
    String output,
    Future<T> Function() work,
  ) async {
    if (_isHeld) return await work();
    Directory(base).createSync(recursive: true);
    final path = '$base/$_light';
    final file = Flock(path, create: true);
    try {
      if (!file.tryLock()) {
        final who = _read('$path.holder');
        final by = who.isEmpty ? 'another check' : who;
        _say(output, 'waiting for light slot held by $by');
        await file.lock();
      }
      return await _named(path, card, command, work);
    } finally {
      file.close();
    }
  }

  /// Who has the slots, the oldest build first; empty when nobody has one.
  String holders() {
    String since(String holder) =>
        holder.substring(holder.lastIndexOf(' since ') + 1);
    final found =
        [for (var at = 0; at < slots; at++) _read('${_lockOf(at)}.holder')]
            .where((holder) => holder.isNotEmpty)
            .toList()
          ..sort((a, b) => since(a).compareTo(since(b)));
    return found.join(' + ');
  }

  String _lockOf(int slot) =>
      slot == 0 ? '$base/build.lock' : '$base/build.lock.$slot';

  /// A free slot. When an old program has them all, it waits for the first.
  Future<Flock> _slot(void Function(int ahead) onWait) async {
    for (;;) {
      for (var at = 0; at < slots; at++) {
        final file = Flock(_lockOf(at), create: true);
        if (file.tryLock()) return file;
        file.close();
      }
      onWait(0);
      final first = Flock(_lockOf(0), create: true);
      if (await first.lock(slots == 1 ? null : kRecheck)) return first;
      first.close();
    }
  }

  /// Runs [work] while the file beside [lock] says who has it.
  Future<T> _named<T>(
    String lock,
    String card,
    String command,
    Future<T> Function() work,
  ) async {
    final since = stamp(DateTime.now());
    writeText(
      '$lock.holder',
      '$card (${shortOf(command)}) since $since\n',
      durable: false,
    );
    try {
      return await work();
    } finally {
      File('$lock.holder').writeAsStringSync('');
    }
  }
}

void _say(String output, String line) =>
    File(output).writeAsStringSync('$line\n', mode: .append);

String _read(String path) {
  try {
    return File(path).readAsStringSync().trim();
  } on FileSystemException {
    return '';
  }
}

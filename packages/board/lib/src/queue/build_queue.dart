/// Builds run in the order of their tickets. Python: `runner/buildqueue.py`,
/// shell: `buildlock_queue.sh`; all three share the files.
library;

import 'dart:io';
import 'dart:math';

import 'package:board/src/flock.dart';
import 'package:board/src/places.dart';
import 'package:board/src/queue/room.dart';
import 'package:board/src/queue/ticket.dart';

/// How long a waiter waits for one ticket before it counts again.
const Duration kRecheck = Duration(seconds: 2);
const String _lock = 'build.queue.lock';
const int _digits = 12;
const Duration _park = Duration(seconds: 120);
const Duration _hold = Duration(seconds: 20);
const Duration _reserve = Duration(seconds: 300);
const Duration _aged = Duration(seconds: 600);
const Map<String, int> _levels = {'high': 0, 'medium': 1, 'low': 2};
final RegExp _card = RegExp(r'^[A-Za-z0-9][A-Za-z0-9_.-]*$');
final RegExp _startsWithDigit = RegExp('^[0-9]');

/// The priority of [card] in its run folder; `medium` when nobody says so.
String levelOf(String base, String card) {
  if (!_card.hasMatch(card)) return 'medium';
  final umbrella = '$base/${card.split('-').first}-0/children/$card';
  for (final run in ['$base/$card', umbrella]) {
    final String text;
    try {
      text = File('$run/priority').readAsStringSync();
    } on FileSystemException {
      continue;
    }
    final word = text.trim().split(RegExp(r'\s+')).first;
    return _levels.containsKey(word) ? word : 'medium';
  }
  return 'medium';
}

/// The place of a waiting [build]: 0 goes first. One that waits since [aged]
/// or longer has 0 too.
int rankOf(String base, Ticket build, String aged) {
  final isOld =
      _startsWithDigit.hasMatch(build.since) &&
      build.since.compareTo(aged) <= 0;
  return isOld ? 0 : _levels[levelOf(base, build.card)]!;
}

String _cutoff() => stamp(DateTime.now().subtract(_aged));

/// How long ago [path] changed; null when it is gone.
Duration? _age(String path) {
  final found = FileStat.statSync(path);
  return found.type == .notFound
      ? null
      : DateTime.now().difference(found.modified);
}

void _unlink(String path) {
  try {
    File(path).deleteSync();
  } on PathNotFoundException {
    // Another look was faster.
  }
}

/// Whether the card of this kept place is away so long that others may go.
bool _hasLeft(String path, Ticket build) =>
    build.state == 'parked' && (_age(path) ?? Duration.zero) >= _hold;

/// Deals with a dead ticket whose lock we have: true when its place is kept.
///
/// A check of the board keeps it for a new start of the server, a card for its
/// next call of the same command.
bool _isKept(String path, Flock file) {
  final build = Ticket.read(path);
  if (!file.isAt(path)) return false;
  final age = _age(path);
  if (age == null) return false;
  if (build.state == 'parked') {
    if (age < _park) return true;
  } else if (build.isBoard) {
    if (build.state != 'gone') {
      File(path).writeAsStringSync(build.as('gone').line);
      return true;
    }
    if (age < _reserve) return true;
  }
  _unlink(path);
  return false;
}

/// The live tickets in [base], the first one first. A dead one found on the way
/// is settled.
List<Ticket> listing(String base) {
  final live = <Ticket>[];
  for (final path in tickets(base)) {
    final file = Flock.of(path);
    if (file == null) continue;
    try {
      if (file.tryLock()) {
        _isKept(path, file);
        continue;
      }
      final build = Ticket.read(path);
      // Else another process only looks at the kept place.
      if (build.state != 'parked') live.add(build);
    } finally {
      file.close();
    }
  }
  return live;
}

/// A waiter in [base] with the ticket [mine].
class _Waiter {
  new(this.base, this.mine, this.room);

  final String base;
  final String mine;
  final int Function() room;

  /// The places of the board that it may pass.
  final Set<String> passed = {};

  Ticket get own => Ticket.read(mine);

  /// Whether [build] at [path] goes before this one.
  bool isBefore(String path, Ticket build, String aged) {
    final other = rankOf(base, build, aged);
    final me = rankOf(base, own, aged);
    return other == me ? path.compareTo(mine) < 0 : other < me;
  }

  /// The tickets that go first: the waiters, then the builds that run.
  List<String> ahead() {
    final aged = _cutoff();
    final waiting = <(int, String)>[];
    final held = <String>[];
    for (final path in tickets(base)) {
      if (path == mine || passed.contains(path)) continue;
      final file = Flock.of(path);
      if (file == null) continue;
      try {
        final build = Ticket.read(path);
        if (!file.tryLock()) {
          if (build.state == 'held') {
            held.add(path);
            continue;
          }
        } else if (!_isKept(path, file)) {
          continue;
        } else if (build.state != 'parked') {
          passed.add(path);
          continue;
        }
        if (isBefore(path, build, aged) && !_hasLeft(path, build)) {
          waiting.add((rankOf(base, build, aged), path));
        }
      } finally {
        file.close();
      }
    }
    waiting.sort(
      (a, b) => a.$1 == b.$1 ? a.$2.compareTo(b.$2) : a.$1.compareTo(b.$1),
    );
    return [for (final (_, path) in waiting) path, ...held];
  }

  /// Whether the memory or the CPUs are too short beside [ahead]. The only
  /// build always goes.
  bool isShort(List<String> ahead) {
    final live = [
      for (final build in ahead.map(Ticket.read))
        if (build.state == 'held' || build.state == 'wait') build,
    ];
    if (live.isEmpty) return false;
    final me = own;
    final all = [me, ...live];
    if (all.any(isWhole) || ahead.length >= most(base, all)) return true;
    return room() < live.map(grows).fold(needs(me.command), (a, b) => a + b);
  }

  /// Each kept place that this build passes gets the next turn.
  Future<void> letNext() async {
    final aged = _cutoff();
    for (final path in tickets(base)) {
      final build = Ticket.read(path);
      if (!_hasLeft(path, build) ||
          build.since.compareTo(aged) <= 0 ||
          !isBefore(path, build, aged)) {
        continue;
      }
      final file = Flock.of(path);
      if (file == null) continue;
      try {
        final isOurs = await file.lock(const Duration(seconds: 1));
        if (!isOurs || !_hasLeft(path, Ticket.read(path))) continue;
        final then = File(path).lastModifiedSync();
        File(path)
          ..writeAsStringSync(build.as('parked', since: aged).line)
          ..setLastModifiedSync(then); // It is kept no longer than before.
      } on FileSystemException {
        continue; // Gone.
      } finally {
        file.close();
      }
    }
  }

  /// Waits until fewer than [slots] go first and there is room.
  Future<void> wait(void Function(int ahead) onWait, int slots) async {
    for (;;) {
      final first = ahead();
      if (first.length < slots && !isShort(first)) break;
      final file = Flock.of(first.last);
      if (file == null) continue;
      try {
        onWait(first.length);
        if (file.tryLock()) {
          // Only a kept place goes first: nobody to wait for.
          file.unlock();
          await Future<void>.delayed(kRecheck ~/ 2);
          continue;
        }
        final isHeld = Ticket.read(first.last).state == 'held';
        final limit = slots == 1 && isHeld ? null : kRecheck;
        if (await file.lock(limit)) passed.clear();
      } finally {
        file.close();
      }
    }
    await letNext();
  }
}

/// The kept place of this very check, after a new start of the server.
(String, Flock)? _claimed(String base, Ticket wanted) {
  for (final path in tickets(base)) {
    final build = Ticket.read(path);
    if (!build.isBoard ||
        build.card != wanted.card ||
        build.command != wanted.command) {
      continue;
    }
    final file = Flock.of(path);
    if (file == null) continue;
    if (!file.tryLock()) {
      file.close(); // The same check runs somewhere else.
      continue;
    }
    final isLate = (_age(path) ?? _reserve) >= _reserve;
    if (build.state == 'gone' && isLate) {
      _unlink(path);
      file.close();
      continue;
    }
    // It keeps the start of its wait.
    File(path).writeAsStringSync(wanted.as('wait', since: build.since).line);
    return (path, file);
  }
  return null;
}

(String, Flock) _newTicket(String base, Ticket wanted) {
  final last = tickets(base).lastOrNull;
  final number = last == null ? 1 : int.parse(nameOf(last)) + 1;
  final fresh = '$base/$kQueue/.new.$pid';
  final file = Flock(fresh, create: true)..tryLock();
  final path = '$base/$kQueue/${'$number'.padLeft(_digits, '0')}';
  File(fresh)
    ..writeAsStringSync(wanted.line)
    ..renameSync(path);
  return (path, file);
}

/// Waits for the turn of [command], and runs [work] with the ticket. [work]
/// gets a call that says that the build runs.
///
/// [room] gives the free memory in MB.
Future<T> queued<T>(
  String base,
  String card,
  String command, {
  required void Function(int ahead) onWait,
  required int Function() room,
  required Future<T> Function(void Function() mark) work,
  int slots = 1,
}) async {
  final queue = Directory('$base/$kQueue')..createSync(recursive: true);
  final wanted = Ticket(
    0,
    pid: pid,
    card: card,
    command: shortOf(command),
    since: stamp(DateTime.now()),
    isBoard: true,
  );
  final (path, file) = await withFlock('$base/$_lock', () async {
    for (final entry in queue.listSync(followLinks: false)) {
      if (nameOf(entry.path).startsWith('.new.')) _unlink(entry.path);
    }
    return _claimed(base, wanted) ?? _newTicket(base, wanted);
  });
  try {
    await _Waiter(base, path, room).wait(onWait, max(slots, 1));
    return await work(() {
      final held = wanted.as('held', since: stamp(DateTime.now()));
      File(path).writeAsStringSync(held.line);
    });
  } finally {
    _unlink(path);
    file.close();
  }
}

/// Holds one turn of a session. Python: `runner/turnhost.py`.
library;

import 'dart:async';
import 'dart:io';

import 'package:python_compat/python_compat.dart';
import 'package:run_hosts/src/child.dart';
import 'package:run_hosts/src/proc.dart';
import 'package:run_hosts/src/queue.dart';
import 'package:run_hosts/src/store.dart';

const int _superseded = 125;
const int _badInvocation = 126;
const int _notStarted = 127;

typedef _Invocation = ({
  List<String> command,
  String folder,
  Map<String, String> environment,
  double? limit,
  String? lock,
});

/// Reads the file of the turn and deletes it: it holds secrets.
_Invocation? _take(File file) {
  try {
    final data = pythonJsonDecode(file.readAsStringSync());
    file.deleteSync();
    if (data
        case {
          'argv': final List<Object?> command,
          'cwd': final String folder,
          'env': final Map<String, Object?> environment,
        }
        when command.isNotEmpty) {
      return (
        command: command.cast(),
        folder: folder,
        environment: environment.cast(),
        limit: switch (data['timeout']) {
          final num limit => limit.toDouble(),
          _ => null,
        },
        lock: switch (data['lock']) {
          final String lock when lock.isNotEmpty => lock,
          _ => null,
        },
      );
    }
  } on FileSystemException {
    return null;
  } on FormatException {
    return null;
  }
  return null;
}

/// What the server wrote about the turn of [run].
Map<String, Object?> _record(String run) {
  try {
    final data = pythonJsonDecode(File('$run/turn.pid').readAsStringSync());
    return data is Map<String, Object?> ? data : const {};
  } on FileSystemException {
    return const {};
  } on FormatException {
    return const {};
  }
}

/// The time that a turn worked: it stands still while the turn says nothing
/// and waits for a place in the build queue.
class _Clock {
  new(this.stream, {required this.isQueued}) : _size = stream.statSync().size;

  final File stream;
  final bool Function() isQueued;
  final Stopwatch _all = Stopwatch()..start();
  int _size;
  Duration _looked = .zero;
  Duration paused = .zero;

  /// Takes one look at the turn.
  Duration get worked {
    final now = _all.elapsed;
    final size = stream.statSync().size;
    if (size == _size && isQueued()) paused += now - _looked;
    _size = size;
    _looked = now;
    return now - paused;
  }
}

/// Runs the turn [stem] of [run] to its end and writes down how it ended.
///
/// SIGTERM stops the turn, and the record comes all the same. [look] is the
/// time between two looks at the clock.
Future<void> hostTurn(
  String run,
  String stem, {
  Duration look = const Duration(seconds: 1),
}) async {
  void finish(int code, {int? id, String? error, bool over = false}) =>
      writeJson('$run/$stem.exit.json', {
        'code': code,
        'ended': secondsOf(DateTime.now()),
        'pid': id,
        'error': ?error,
        if (over) 'timeout': true,
      });

  final stops = Stops();
  Timer? timer;
  try {
    final turn = _take(File('$run/$stem.invoke.json'));
    if (turn == null) {
      const why = 'the invocation file is missing or unreadable';
      return finish(_badInvocation, error: why);
    }
    // The server gave this turn up: another one may run already.
    if (_record(run)['stem'] != stem) {
      const why = 'the server no longer waits for this turn';
      return finish(_superseded, error: why);
    }
    final stream = File('$run/$stem.stream.jsonl');
    final errors = File('$run/$stem.stderr.log');
    final Child child;
    try {
      child = await Child.start(
        turn.command,
        folder: turn.folder,
        environment: turn.environment,
        output: stream.path,
        errors: errors.path,
      );
    } on ProcessException catch (error) {
      return finish(_notStarted, error: '$error');
    }
    stops.passTo(child);
    writeJson('$run/turn.pid', {
      ..._record(run),
      'pid': child.id,
      'start': startOf(child.id),
      'host_pid': pid,
      'host_start': startOf(pid),
    });
    var over = false;
    if (turn.limit case final limit?) {
      final lock = turn.lock;
      final clock = _Clock(
        stream,
        isQueued: () => lock != null && isQueued(child.id, run, lock),
      );
      timer = Timer.periodic(look, (_) {
        if (over || stops.asked) return;
        if (clock.worked.inMicroseconds < limit * 1e6) return;
        over = true;
        final free = clock.paused.inSeconds;
        errors.writeAsStringSync(
          'turn exceeded its ${pythonGeneral(limit)} s limit, $free s on the '
          'build lock not counted: stopped by the host\n',
          mode: .append,
        );
        child.stop();
      });
    }
    finish(await child.code, id: child.id, over: over);
  } finally {
    timer?.cancel();
    await stops.cancel();
  }
}

/// A process with a group of its own.
library;

import 'dart:async';
import 'dart:io';

/// How long the group has between the first signal and the last one.
const Duration kGrace = Duration(seconds: 3);

// The output goes straight to the files: nobody has to read it.
const String _toFile =
    r'exec >>"$1" 2>>"$2" </dev/null || exit 127; shift 2; exec "$@"';

/// A command that writes to files and stops as a whole.
class Child {
  new _(this._process) {
    unawaited(_process.stdout.drain<void>());
    unawaited(_process.stderr.drain<void>());
    unawaited(_process.exitCode.then((_) => _last?.cancel()));
  }

  final Process _process;
  Timer? _last;

  /// Starts [command]; throws a [ProcessException] when that is not possible.
  ///
  /// Without [errors] all that it writes goes to [output].
  static Future<Child> start(
    List<String> command, {
    required String folder,
    required Map<String, String> environment,
    required String output,
    String? errors,
  }) async => Child._(
    await Process.start(
      '/usr/bin/setsid',
      ['/bin/sh', '-c', _toFile, 'sh', output, errors ?? output, ...command],
      workingDirectory: folder,
      environment: environment,
      includeParentEnvironment: false,
    ),
  );

  /// Its process, which is the group too.
  int get id => _process.pid;

  /// How it ended; -N after the signal N.
  Future<int> get code => _process.exitCode;

  /// Asks the group to end, and ends it after [kGrace].
  void stop() {
    if (_last != null) return;
    Process.killPid(-id);
    _last = Timer(kGrace, () => Process.killPid(-id, ProcessSignal.sigkill));
  }
}

/// Passes a stop of this host on to what it holds.
class Stops {
  /// Listens until [cancel].
  new() {
    for (final signal in [ProcessSignal.sigterm, ProcessSignal.sigint]) {
      _heard.add(
        signal.watch().listen((_) {
          asked = true;
          _child?.stop();
        }),
      );
    }
  }

  final List<StreamSubscription<ProcessSignal>> _heard = [];
  Child? _child;

  /// Whether somebody asked this host to stop.
  bool asked = false;

  /// Passes stops on to [child], also one that came before.
  void passTo(Child child) {
    _child = child;
    if (asked) child.stop();
  }

  /// Listens no more.
  Future<void> cancel() async {
    for (final signal in _heard) {
      await signal.cancel();
    }
  }
}

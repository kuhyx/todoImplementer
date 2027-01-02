/// A process with a group of its own.
library;

import 'dart:async';
import 'dart:io';

/// How long the group has between the first signal and the last one.
const Duration kGrace = Duration(seconds: 3);

// The output goes straight to the file: nobody has to read it.
const String _toFile =
    r'exec >>"$1" 2>&1 </dev/null || exit 127; shift; exec "$@"';

/// A command that writes to a file and stops as a whole.
class Child {
  new _(this._process) {
    unawaited(_process.stdout.drain<void>());
    unawaited(_process.stderr.drain<void>());
    unawaited(_process.exitCode.then((_) => _last?.cancel()));
  }

  final Process _process;
  Timer? _last;

  /// Starts [command]; throws a [ProcessException] when that is not possible.
  static Future<Child> start(
    List<String> command, {
    required String folder,
    required Map<String, String> environment,
    required String output,
  }) async => Child._(
    await Process.start(
      '/usr/bin/setsid',
      ['/bin/sh', '-c', _toFile, 'sh', output, ...command],
      workingDirectory: folder,
      environment: environment,
      includeParentEnvironment: false,
    ),
  );

  /// Its process, which is the group too.
  int get id => _process.pid;

  /// How it ended; 128 + N after the signal N.
  Future<int> get code async {
    final code = await _process.exitCode;
    return code < 0 ? 128 - code : code;
  }

  /// Asks the group to end, and ends it after [kGrace].
  void stop() {
    if (_last != null) return;
    Process.killPid(-id);
    _last = Timer(kGrace, () => Process.killPid(-id, ProcessSignal.sigkill));
  }
}

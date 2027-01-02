/// Starts programs side by side and hands signals on to them.
library;

import 'dart:async';
import 'dart:io';

import 'package:session_tools/src/system.dart';

/// A program that this one started.
class Run {
  new _(this._process) {
    ended = _process.exitCode.then((code) => this.code = code);
  }

  final Process _process;

  /// How it ended; null while it runs.
  int? code;

  /// Ends with the program.
  late final Future<int> ended;

  /// Its number.
  int get pid => _process.pid;
}

/// Starts [command], which shares the streams of this program.
///
/// With [output] it reads nothing and writes all to that file. With [errors]
/// its errors go to that end of a pipe.
Future<Run> start(
  List<String> command, {
  Map<String, String> environment = const {},
  String? output,
  int? errors,
}) async {
  // Dart has no way to give a program a file. The shell becomes the program.
  final words = switch ((output, errors)) {
    (final String file, _) => [
      ...['-c', r'exec "$@" >"$0" 2>&1 </dev/null', file],
    ],
    (_, final int end) => ['-c', 'exec "\$@" 2>&$end $end>&-', 'run'],
    _ => ['-c', r'exec "$@"', 'run'],
  };
  return Run._(
    await Process.start(
      '/bin/bash',
      [...words, ...command],
      environment: environment,
      mode: .inheritStdio,
    ),
  );
}

/// Hands a signal that ends this program on to [runs], and calls [cleanUp].
void passSignals(List<Run> runs, {void Function()? cleanUp}) {
  for (final signal in [
    ProcessSignal.sigterm,
    ProcessSignal.sigint,
    ProcessSignal.sighup,
  ]) {
    signal.watch().listen((_) {
      for (final run in runs) {
        if (run.code == null) run._process.kill(signal);
      }
      cleanUp?.call();
      exit(128 + signal.signalNumber);
    });
  }
}

/// The path of the program [name]; it stays as it is when it has a folder.
String findProgram(String name) {
  if (name.contains('/')) return name;
  final folders = (Platform.environment['PATH'] ?? '/usr/bin').split(':');
  return folders
      .map((folder) => '$folder/$name')
      .firstWhere(
        (path) => FileStat.statSync(path).mode & 0x49 != 0 && _isFile(path),
        orElse: () => '/usr/bin/$name',
      );
}

bool _isFile(String path) => FileSystemEntity.isFileSync(path);

/// Becomes [command], which is looked up in the PATH.
Never turnInto(
  List<String> command, {
  Map<String, String> environment = const {},
  String? name,
}) {
  final program = findProgram(command.first);
  become(
    program,
    command.sublist(1),
    environment: environment,
    name: name ?? command.first,
  );
  stderr.writeln('flutter_run: $program does not start');
  exit(127);
}

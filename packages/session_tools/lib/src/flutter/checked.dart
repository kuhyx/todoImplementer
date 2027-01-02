/// A run of the faster mode that fails when its code does not compile.
/// Python: `runner/flutter_checked.py`.
///
/// In that mode flutter prints the errors of the compiler. It runs the tests
/// all the same and says that they passed (9174cc3b).
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:session_tools/src/flutter/runs.dart';
import 'package:session_tools/src/system.dart';

// The line of the compiler, `lib/a.dart:41:22: Error: ...`. The colour code of
// a terminal may come first.
final RegExp _uncompiled = RegExp(
  r'^\S.*?\.dart:\d+:\d+: Error: ',
  multiLine: true,
);

/// What such a run says at its end.
const String kUncompiled =
    'The code does not compile (the error is above), so this run failed.';

/// Whether flutter printed an error of the compiler in [text].
bool isUncompiled(String text) => _uncompiled.hasMatch(text);

/// Runs [command] and returns how it ended; 1 when flutter passed code that
/// does not compile.
Future<int> runChecked(List<String> command) async {
  final runs = <Run>[];
  passSignals(runs);
  // The errors of the compiler go there; what a test prints does not.
  final pipe = openPipe();
  final run = await start(command, errors: pipe.into);
  runs.add(run);
  closeEnd(pipe.into);
  final seen = BytesBuilder(copy: false);
  final read = Completer<void>();
  final reader = File('/proc/self/fd/${pipe.from}').openRead().listen((some) {
    seen.add(some);
    stderr.add(some);
  }, onDone: read.complete);
  final code = await run.ended;
  // A program that flutter left behind may keep the pipe open.
  await read.future.timeout(const Duration(seconds: 2), onTimeout: () {});
  unawaited(reader.cancel());
  await stderr.flush();
  if (!isUncompiled(utf8.decode(seen.takeBytes(), allowMalformed: true))) {
    return code;
  }
  stdout.writeln(kUncompiled);
  return code == 0 ? 1 : code;
}

import 'dart:io';

import 'package:session_tools/src/flutter/checked.dart';
import 'package:session_tools/src/flutter/parts.dart';
import 'package:session_tools/src/flutter/testers.dart';
import 'package:session_tools/src/flutter/view.dart';
import 'package:session_tools/src/system.dart';

const String _usage = '''
flutter_run parts FOLDER FLUTTER test ARGS...   a test run, in parts when it is big
flutter_run checked LOCK FLUTTER ARGS...        a run that fails on code that does not compile
flutter_run view FOLDER USER GROUP COMMAND...   a command that sees the repo at fixed paths
flutter_run tester TESTER ARGS...               the tester of flutter, once per share''';

/// The build queue (`buildlock.sh`) starts `parts` in place of a `flutter
/// test`. That starts the others.
Future<void> main(List<String> arguments) async {
  final code = switch (arguments) {
    ['parts', final folder, ...final command] when command.contains('test') =>
      await runParts(folder, command),
    ['checked', final lock, ...final command] => await _check(lock, command),
    ['view', final folder, final user, final group, ...final command] => _enter(
      folder,
      [user, group],
      command,
    ),
    ['tester', final tester, ...final words] => await runTesters(tester, words),
    _ => _help(),
  };
  await stdout.flush();
  exit(code);
}

Future<int> _check(String lock, List<String> command) {
  keepPrivate(int.parse(lock));
  return runChecked(command);
}

int _enter(String folder, List<String> ids, List<String> command) {
  final view = View.layOut(folder);
  if (view == null) {
    stderr.writeln('flutter_run: no view of ${Directory.current.path}');
    return 1;
  }
  view.enter(ids, command);
}

int _help() {
  stderr.writeln(_usage);
  return 2;
}

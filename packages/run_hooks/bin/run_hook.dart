import 'dart:io';

import 'package:run_hooks/run_hooks.dart';

/// `run_hook NAME` with the input of the hook on stdin.
Future<void> main(List<String> arguments) =>
    runHook(arguments.firstOrNull ?? '', stdin, Platform.environment);

/// Reads the input of a hook and says what it answers.
library;

import 'dart:convert';

import 'package:python_compat/python_compat.dart';
import 'package:run_hooks/src/commands.dart';
import 'package:run_hooks/src/images.dart';
import 'package:run_hooks/src/jobs.dart';
import 'package:run_hooks/src/status.dart';

/// An object as JSON has it.
typedef Json = Map<String, Object?>;

/// What the hook [name] prints for [input]; null lets the call pass.
///
/// It never fails: a hook that breaks must not stop a session.
Future<String?> runHook(
  String name,
  Stream<List<int>> input,
  Map<String, String> environment,
) async {
  try {
    final data = pythonJsonDecode(await utf8.decodeStream(input))! as Json;
    if (name == 'ti_status') {
      noteEvent(data, environment);
      return null;
    }
    final said = switch (name) {
      'bash_bg' => jobVerdict(data),
      'cache_guard' => guardVerdict(data),
      'stop_bg' => stopVerdict(data, const Processes()),
      'shrink_read' => await readVerdict(data, environment),
      _ => null,
    };
    return said == null ? null : pythonJsonEncode(said);
  } on Object {
    return null;
  }
}

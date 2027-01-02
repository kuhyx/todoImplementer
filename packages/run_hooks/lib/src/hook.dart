/// Reads the input of a hook and does what it asks.
library;

import 'dart:convert';

import 'package:python_compat/python_compat.dart';
import 'package:run_hooks/src/status.dart';

/// An object as JSON has it.
typedef Json = Map<String, Object?>;

/// Runs the hook [name] on [input].
///
/// It never fails: a hook that breaks must not stop a session.
Future<void> runHook(
  String name,
  Stream<List<int>> input,
  Map<String, String> environment,
) async {
  try {
    final data = pythonJsonDecode(await utf8.decodeStream(input))! as Json;
    if (name == 'ti_status') noteEvent(data, environment);
  } on Object {
    return;
  }
}

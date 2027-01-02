/// The lines that mark a text as work the board made by itself.
library;

import 'package:python_compat/python_compat.dart';

final RegExp _signature = pythonRegExp(
  r'^[ \t]*Error-Signature:[ \t]*(\S+)[ \t]*$',
  multiLine: true,
);
final RegExp _resetKey = pythonRegExp(
  r'^[ \t]*Reset-Key:[ \t]*(\S+)[ \t]*$',
  multiLine: true,
);

/// The `app:signature` of each `Error-Signature:` line in [text].
List<String> signatures(String text) => [
  for (final found in _signature.allMatches(text)) found.group(1)!,
];

/// Whether the board made this work, not kuhy.
bool isOwn(String text) =>
    _signature.hasMatch(text) || _resetKey.hasMatch(text);

/// Whether the error with this [key] is fixed even if no commit says so.
///
/// Its source finds these again when they come back: stray edits, a red or a
/// cut step of the run without limits, a heavy build.
bool needsNoCommit(String key) {
  final colon = key.indexOf(':');
  final signature = colon < 0 ? '' : key.substring(colon + 1);
  return signature.endsWith('-stray') ||
      const ['nolimit-', 'slow-nolimit-', 'heavy-'].any(signature.startsWith);
}

/// What each API call was made for, from the tools that the one before it
/// used. Python: `tokens_api/call_triggers.py`.
library;

import 'package:python_compat/python_compat.dart';

/// The first call after a prompt.
const String kPromptTrigger = 'prompt';
const String _other = 'other';

/// One use of a tool.
typedef ToolCall = ({
  String name,
  String family,
  String target,
  bool hasImages,
  int resultTokens,
});

final RegExp _test = pythonRegExp(
  r'\b(?:pytest|vitest)\b|\bflutter\s+test\b|\bmake\s+(?:test|fast)\b'
  r'|\bgo\s+test\b|\bcargo\s+test\b',
);

/// A command that only waits: it starts with the wait, or holds a watcher.
final RegExp _waitStart = pythonRegExp(
  r'^\s*(?:sleep|until|while)\b|\btail\b.*--pid|\binotifywait\b'
  r'|\bgh\s+run\s+watch\b',
);
final RegExp _waitAny = pythonRegExp(r'\bsleep\b');

String _bash(String command) {
  if (_waitStart.hasMatch(command)) return 'wait';
  if (_test.hasMatch(command)) return 'test';
  return _waitAny.hasMatch(command) ? 'wait' : _other;
}

/// The class of one [call].
String classOf(ToolCall call) {
  if (call.hasImages || call.family == 'Read:image') return 'screenshot';
  return switch (call.name) {
    'Bash' => _bash('${call.target} ${call.family}'),
    'Monitor' || 'TaskOutput' || 'ScheduleWakeup' => 'wait',
    final name when name.endsWith('__await_reply') => 'wait',
    'Edit' || 'Write' || 'NotebookEdit' || 'MultiEdit' => 'edit',
    'Read' || 'Grep' || 'Glob' => 'read',
    'Agent' || 'Task' => 'subagent',
    _ => _other,
  };
}

/// The class of the one of [calls] with the longest result.
String triggerOf(List<ToolCall> calls) => calls.isEmpty
    ? _other
    : classOf(calls.reduce((a, b) => b.resultTokens > a.resultTokens ? b : a));

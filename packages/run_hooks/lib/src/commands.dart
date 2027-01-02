/// Shell commands that a session may not run.
/// Python: `runner/hooks/bash_bg.py` and `runner/hooks/cache_guard.py`.
library;

import 'package:python_compat/python_compat.dart';
import 'package:run_hooks/src/hook.dart';
import 'package:run_hooks/src/reasons.dart';

final RegExp _waits = pythonRegExp(
  r'(?:^|[\s;&|(])(?:sleep\s|tail\s+--pid|inotifywait\b)',
);

// `rm` of a shared cache under the home folder, or a clean of a whole cache.
final RegExp _sharedCache = pythonRegExp(
  r'(?:^|[\s;&|(])rm\s[^;&|]*(?:~|\$HOME|\$\{HOME\}|/home/[^/\s]+)/'
  r'(?:\.pub-cache|\.cache/flutter|\.cache/pip|\.gradle|\.m2|\.npm|\.cargo'
  r'|\.fvm|fvm|\.local/share/pnpm)'
  r'''(?=[/\s'"]|$)|\bpub\s+cache\s+clean\b''',
);

// A worktree writes the identity into the checkout that it belongs to.
final RegExp _identity = pythonRegExp(
  r'\bgit\b[^;&|\n]*\sconfig\s[^;&|\n]*\buser\.(?:name|email)\s+'
  r'(?!\d*[<>])[^\s;&|<>)]',
);

Json? _input(Json data) => switch (data['tool_input']) {
  final Json input => input,
  _ => null,
};

Json _deny(String reason) => {
  'hookSpecificOutput': {
    'hookEventName': 'PreToolUse',
    'permissionDecision': 'deny',
    'permissionDecisionReason': reason,
  },
};

/// Refuses a call in the background and a command that waits.
Json? jobVerdict(Json data) {
  final input = _input(data);
  if (input == null) return null;
  if (input['run_in_background'] == true) return _deny(kUseRunJob);
  return _waits.hasMatch('${input['command'] ?? ''}') ? _deny(kWaits) : null;
}

/// Refuses to delete a shared cache and to set the author of commits.
Json? guardVerdict(Json data) {
  final command = '${_input(data)?['command'] ?? ''}';
  if (_sharedCache.hasMatch(command)) return _deny(kSharedCache);
  return _identity.hasMatch(command) ? _deny(kIdentity) : null;
}

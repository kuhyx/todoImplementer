/// Browsers that left the group or the command that started them.
library;

import 'dart:io';

import 'package:board/src/places.dart';
import 'package:board/src/watch/pc.dart';

const String _headless = '--headless';
const String _flutter = '/flutter_tools_chrome_device.'; // In its profile.
const Set<String> _shells = {'bash', 'sh'}; // `chromium` may be a script.
const Set<String> _browsers = {
  ...{'chrome', 'chrome-headless-shell', 'chromium', 'godot', 'google-chrome'},
  'headless_shell',
};
final RegExp _digits = RegExp(r'^[0-9]+$');

/// Chromium asks systemd for a scope of its own. One without a window counts
/// as a part of the command above it. Any other may be kuhy's own.
class Strays {
  /// Below the terminals of [pc].
  const new(this.pc);

  /// The PC.
  final Pc pc;

  /// The processes of each such browser, by its first one.
  Map<int, List<int>> look() {
    final top = '${pc.manager}/$kTerminals';
    final found = <int, List<int>>{};
    for (final slice in pc.foldersIn(top)) {
      if (!slice.endsWith('.slice')) continue;
      for (final scope in pc.foldersIn('$top/$slice')) {
        if (!scope.endsWith('.scope')) continue;
        // `app-org.chromium.Chromium-1393519.scope`
        final name = scope.substring(0, scope.length - '.scope'.length);
        final first = name.substring(name.lastIndexOf('-') + 1);
        if (!_digits.hasMatch(first)) continue;
        final pid = int.parse(first);
        if (!pc.of(pid, 'cmdline').contains(_headless)) continue;
        found[pid] = pc.members('$top/$slice/$scope');
      }
    }
    return found;
  }
}

/// The command of [pid]; empty when it is gone. Chromium writes its own as one
/// text, with spaces in place of the ends.
List<String> _commandOf(Pc pc, int pid) {
  final text = pc.of(pid, 'cmdline').replaceFirst(RegExp(r'\x00+$'), '');
  final words = text.split('\x00');
  return words.length == 1 ? text.split(' ') : words;
}

bool _isWindowless(List<String> command) {
  final names = command.take(2).map(nameOf).toList();
  final isScript = _shells.contains(names.first) && names.length > 1;
  return _browsers.contains(isScript ? names[1] : names.first) &&
      command.any((word) => word.startsWith(_headless));
}

/// The headless browsers of a `flutter test` whose `flutter` died, and all
/// below them. They have a profile of that one run, so nobody can use them
/// again. Python: `runner/leftbehind.py`.
Set<int> leftBrowsers(Pc pc) {
  final found = <int>{};
  final kids = <int, List<int>>{};
  for (final pid in pc.pids) {
    final parent = pc.parent(pid);
    (kids[parent] ??= []).add(pid);
    final command = _commandOf(pc, pid);
    final isOurs = command.any(
      (word) => word.startsWith('--user-data-dir=') && word.contains(_flutter),
    );
    if (isOurs && _isWindowless(command) && pc.isOrphan(parent)) found.add(pid);
  }
  final left = found.toList();
  while (left.isNotEmpty) {
    for (final kid in kids[left.removeLast()] ?? const <int>[]) {
      if (found.add(kid)) left.add(kid);
    }
  }
  return found;
}

/// Ends the browsers of [leftBrowsers] at once: a busy one may never read a
/// request to end.
void stopLeftBrowsers(Pc pc) {
  for (final pid in leftBrowsers(pc)) {
    pc.signal(pid, ProcessSignal.sigkill);
  }
}

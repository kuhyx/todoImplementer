/// The repos that the night run visits. Python: `nolimit/repos.py`.
library;

import 'dart:io';

import 'package:board/src/places.dart';
import 'package:python_compat/python_compat.dart';

const String _owner = 'kuhyx';
final RegExp _bullet = pythonRegExp(
  r'^[ \t]*[-*][ \t]+([a-z][a-z0-9-]*):[ \t]*`([^`\n]+)`',
  ignoreCase: true,
);
final RegExp _fence = pythonRegExp(r'^[ \t]*(```|~~~)');
final RegExp _origin = pythonRegExp(
  r'\[remote "origin"\][^\[]*?^\s*url\s*=\s*(\S+)',
  multiLine: true,
);
final RegExp _hosted = pythonRegExp(
  r'(?:[a-z+]+://(?:[^@/\s]+@)?[^/\s]+/|[^@/\s]+@[^:/\s]+:)'
  r'([^/\s]+)/([^/\s]+?)(?:\.git)?/?$',
);

/// One clone of a repo of kuhy.
class Checkout {
  /// The clone in [path] of the repo [slug].
  const new(this.path, this.slug);

  /// Its folder.
  final String path;

  /// The repo as `owner/name`.
  final String slug;

  /// The name of its folder.
  String get name => nameOf(path);
}

/// The commands that the bullets of a CLAUDE.md name: the first of each key,
/// outside code fences.
Map<String, String> commandsOf(String text) {
  final found = <String, String>{};
  var isCode = false;
  for (final line in pythonSplitLines(text)) {
    if (_fence.hasMatch(line)) {
      isCode = !isCode;
    } else if (!isCode) {
      final hit = _bullet.firstMatch(line);
      final command = pythonStrip(hit?.group(2) ?? '');
      if (command.isEmpty) continue;
      found.putIfAbsent(hit!.group(1)!.toLowerCase(), () => command);
    }
  }
  return found;
}

/// The CLAUDE.md in [folder]; empty when nobody can read it.
String claudeMd(String folder) => pythonReadText('$folder/CLAUDE.md') ?? '';

/// The repo of the clone in [path] as `owner/name`; null when it is not one of
/// kuhy. It reads the address as written: a rewrite changes where git fetches,
/// not whose repo it is.
String? _slugOf(String path) {
  final config = pythonReadText('$path/.git/config');
  final url = config == null ? null : _origin.firstMatch(config)?.group(1);
  final hosted = url == null ? null : _hosted.firstMatch(url);
  return hosted?.group(1)?.toLowerCase() == _owner
      ? '$_owner/${hosted!.group(2)}'
      : null;
}

/// Each clone in [source], in the order of the names. A linked worktree has a
/// `.git` file and does not count.
List<Checkout> checkoutsIn(String source) {
  if (!Directory(source).existsSync()) return const [];
  final paths = [for (final entry in Directory(source).listSync()) entry.path]
    ..sort(compareByCodePoint);
  return [
    for (final path in paths)
      if (FileSystemEntity.isDirectorySync('$path/.git'))
        if (_slugOf(path) case final slug?) Checkout(path, slug),
  ];
}

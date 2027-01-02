/// Everything that is in the context of each call, whether it is used or not.
/// Python: `tokens/audit/surfaces.py`.
///
/// The list is in code because an audit from memory missed some. A size is an
/// estimate from the disk; what only a real start can measure has none.
library;

import 'dart:io';

import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/files.dart';
import 'package:token_store/src/places.dart';
import 'package:token_store/src/record.dart';

/// One thing that is always loaded.
typedef Surface = ({String name, String detail, int tokens});

const int _bytesPerToken = 4;
const int _head = 4000;

int _sizeOf(String path) {
  final found = File(path);
  return found.existsSync() ? found.lengthSync() : 0;
}

int _treeBytes(String folder) {
  if (!Directory(folder).existsSync()) return 0;
  return Directory(folder)
      .listSync(recursive: true, followLinks: false)
      .where((entry) => entry.path.endsWith('.md'))
      .fold(0, (sum, entry) => sum + _sizeOf(entry.path));
}

/// The names of the personal skills.
List<String> skillNames(Places places) => [
  for (final name in namesIn('${places.claude}/skills'))
    if (File('${places.claude}/skills/$name/SKILL.md').existsSync()) name,
];

/// The names of the MCP servers in the file at [path].
List<String> serverNames(String path) =>
    switch (readObject(path)?['mcpServers']) {
      final Json servers => servers.keys.toList()..sort(compareByCodePoint),
      _ => const [],
    };

/// The characters of the description in the file at [path]; a description can
/// have lines after its first.
int _descriptionLength(String path) {
  final head = firstOf(pythonReadText(path) ?? '', _head);
  final at = head.indexOf('description:');
  if (at < 0) return 0;
  return lengthOf(
    head.substring(at + 'description:'.length).split('\n---').first,
  );
}

/// All of them for the user of [places].
List<Surface> surfacesOf(Places places) {
  Surface surface(String name, String detail, [int bytes = 0]) =>
      (name: name, detail: detail, tokens: bytes ~/ _bytesPerToken);
  final claude = places.claude;
  final settings = readObject('$claude/settings.json') ?? const {};
  final plugins = [
    for (final MapEntry(:key, :value)
        in (objectOf(settings['enabledPlugins']) ?? const {}).entries)
      if (pythonTruthOf(value)) key,
  ]..sort(compareByCodePoint);
  final skills = skillNames(places);
  final active = serverNames('${places.home}/.claude.json').length;
  final parked = serverNames('$claude/mcp-parked.json').length;
  final repos = namesIn(places.home)
      .where((name) => File('${places.home}/$name/.mcp.json').existsSync());
  final own = places.home.replaceAll('/', '-');
  return [
    surface(
      'rules/',
      'always-on, loaded recursively',
      _treeBytes('$claude/rules'),
    ),
    surface('memories/', 'always-on', _treeBytes('$claude/memories')),
    surface('CLAUDE.md', 'global instructions', _sizeOf('$claude/CLAUDE.md')),
    surface(
      'MEMORY.md',
      'auto-memory index',
      _sizeOf('$claude/projects/$own/memory/MEMORY.md'),
    ),
    surface(
      'skill descriptions',
      '${skills.length} personal skills',
      skills.fold(
        0,
        (sum, name) =>
            sum + _descriptionLength('$claude/skills/$name/SKILL.md'),
      ),
    ),
    surface('plugins', plugins.isEmpty ? 'none' : plugins.join(', ')),
    surface('global MCP', '$active active, $parked parked'),
    surface('project .mcp.json', '${repos.length} repos (per-project only)'),
    surface(
      'autoMode.environment',
      'injected in auto mode',
      settings.containsKey('autoMode')
          ? pythonJsonEncode(settings['autoMode']).length
          : 0,
    ),
  ];
}

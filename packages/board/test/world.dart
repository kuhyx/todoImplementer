import 'dart:io';

import 'package:board/src/files.dart';
import 'package:board/src/nolimit/nightly.dart';
import 'package:board/src/places.dart';
import 'package:test/test.dart';

/// A small computer in a temp folder: repos of kuhy whose remotes are folders,
/// an empty build queue and a `capped.sh` without limits.
class World {
  new() : top = Directory.systemTemp.createTempSync('board').path {
    for (final folder in ['bin', 'home/src', 'remotes', 'root', 'temp']) {
      Directory('$top/$folder').createSync(recursive: true);
    }
    script('bin/capped.sh', r'exec "$@"');
    File('$top/room').writeAsStringSync('99999');
  }

  final String top;
  final List<String> said = [];

  String get root => '$top/root';
  String get source => '$top/home/src';

  /// The worktree that the night makes of [name].
  String tree([String name = 'demo']) => '$root/nolimit/$name';

  late final Map<String, String> env = {
    'HOME': '$top/home',
    'PATH': '$top/bin:/usr/bin:/bin',
    'TMPDIR': '$top/temp',
    'TODOIMPL_HOME': root,
    'TODOIMPL_ERROR_STATE_ROOT': '$top/state',
    'TODOIMPL_CAPPED': '$top/bin/capped.sh',
    'TODOIMPL_BUILD_ROOM_FILE': '$top/room',
    'GIT_CONFIG_GLOBAL': '/dev/null',
    'GIT_CONFIG_NOSYSTEM': '1',
    for (final who in ['AUTHOR', 'COMMITTER']) ...{
      'GIT_${who}_NAME': 'Test',
      'GIT_${who}_EMAIL': 'test@example.invalid',
    },
  };

  void delete() => Directory(top).deleteSync(recursive: true);

  String run(String folder, List<String> command) {
    final done = Process.runSync(
      command.first,
      command.sublist(1),
      workingDirectory: folder,
      environment: env,
      includeParentEnvironment: false,
    );
    expect(done.exitCode, 0, reason: '$command: ${done.stderr}');
    return '${done.stdout}'.trim();
  }

  String git(String folder, List<String> words) =>
      run(folder, ['git', ...words]);

  void write(String path, String text) => File(path)
    ..parent.createSync(recursive: true)
    ..writeAsStringSync(text);

  /// Writes an executable below [top].
  void script(String name, String body) {
    write('$top/$name', '#!/bin/bash\n$body\n');
    Process.runSync('chmod', ['755', '$top/$name']);
  }

  /// A clone of `kuhyx/NAME` whose CLAUDE.md has these [commands].
  String repo({
    required Map<String, String> commands,
    String name = 'demo',
    Map<String, String> files = const {},
  }) {
    final bare = '$top/remotes/$name.git';
    final clone = '$source/$name';
    final url = 'https://github.com/kuhyx/$name';
    git(top, ['init', '-q', '--bare', '-b', 'main', bare]);
    git(top, ['init', '-q', '-b', 'main', clone]);
    git(clone, ['remote', 'add', 'origin', url]);
    git(clone, ['config', 'url.$bare.insteadOf', url]);
    change(name, {'CLAUDE.md': claudeMdOf(commands), ...files});
    return clone;
  }

  static String claudeMdOf(Map<String, String> commands) => [
    '# demo\n\n## Commands\n',
    for (final MapEntry(:key, :value) in commands.entries) '- $key: `$value`',
    '',
  ].join('\n');

  /// Puts [files] into the remote of the repo [name].
  void change(String name, Map<String, String> files) {
    final clone = '$source/$name';
    if (isFile('$clone/.git/refs/remotes/origin/main')) {
      git(clone, ['pull', '-q', 'origin', 'main']);
    }
    for (final MapEntry(:key, :value) in files.entries) {
      write('$clone/$key', value);
    }
    git(clone, ['add', '-A']);
    git(clone, ['commit', '-qm', 'change']);
    git(clone, ['push', '-q', 'origin', 'main']);
  }

  /// One night [days] after the first; gives the names of the results.
  Future<Map<String, String>> night({
    List<String> names = const [],
    double days = 0,
    Duration limit = const Duration(minutes: 1),
    DateTime Function()? clock,
    int sideBySide = 8,
  }) async {
    final now = DateTime(
      2027,
      1,
      15,
      9,
    ).add(Duration(seconds: (days * 86400).round()));
    final results = await Night(
      env,
      say: said.add,
      clock: clock ?? () => now,
      limit: limit,
      sideBySide: sideBySide,
    ).run(names);
    return {
      for (final MapEntry(:key, :value) in results.entries) key: value.name,
    };
  }

  String get ticketFile => '$top/state/app-errors/nolimit.json';

  /// The open tickets.
  List<Map<String, Object?>> get tickets => switch (readJson(ticketFile)) {
    {'errors': final List<Object?> errors} => [
      for (final error in errors.cast<Map<String, Object?>>())
        if (error['open'] != false) error,
    ],
    _ => const [],
  };

  List<Object?> get open => [for (final ticket in tickets) ticket['signature']];
}

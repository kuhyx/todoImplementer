/// User units that run from the worktrees of a run. Python: `runner/units.py`.
library;

import 'dart:io';

import 'package:board/src/places.dart';
import 'package:board/src/process.dart';

const Duration _limit = Duration(seconds: 30);

/// What `systemctl --user` says to [words]; null when it fails.
Future<String?> _systemctl(Map<String, String> env, List<String> words) async {
  final given = env['TODOIMPL_SYSTEMCTL'] ?? '';
  try {
    final done = await capture(
      [if (given.isEmpty) 'systemctl' else given, '--user', ...words],
      env: env,
      limit: _limit,
    );
    if (done?.code == 0) return done!.out;
    stderr.writeln('systemctl ${words.first}: ${done?.err ?? 'no answer'}');
  } on ProcessException catch (error) {
    stderr.writeln('systemctl ${words.first}: $error');
  }
  return null;
}

/// The active services whose folder is in a worktree of [run].
Future<List<String>> unitsIn(Map<String, String> env, String run) async {
  final listed = await _systemctl(env, [
    ...['list-units', '--type=service', '--state=active'],
    ...['--plain', '--no-legend', '--no-pager'],
  ]);
  final names = [
    for (final line in (listed ?? '').split('\n'))
      if (line.trim().isNotEmpty) line.trim().split(RegExp(r'\s+')).first,
  ];
  if (names.isEmpty) return [];
  final shown = await _systemctl(env, [
    ...['show', '-p', 'Id', '-p', 'WorkingDirectory', '--', ...names],
  ]);
  final found = <String>[];
  for (final block in (shown ?? '').split('\n\n')) {
    final said = {
      for (final line in block.split('\n'))
        if (line.indexOf('=') case final at when at >= 0)
          line.substring(0, at): line.substring(at + 1),
    };
    // systemd writes `!`, `-`, `+` or `:` before some folders.
    final folder = (said['WorkingDirectory'] ?? '').replaceFirst(
      RegExp('^[!+:-]+'),
      '',
    );
    if (folder != run && isIn(folder, run)) {
      final isWork = folder.substring(run.length + 1).startsWith('wt');
      if (isWork && said['Id'] != null) found.add(said['Id']!);
    }
  }
  return found;
}

/// Stops the units [names]; a failure is a line on stderr.
Future<void> stopUnits(Map<String, String> env, List<String> names) =>
    _systemctl(env, ['stop', '--', ...names]);

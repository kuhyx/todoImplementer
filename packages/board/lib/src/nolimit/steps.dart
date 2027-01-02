/// Runs one command of a repo as a step of the night. Python:
/// `nolimit/steps.py` says why each limit is as it is.
library;

import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:board/src/git.dart';
import 'package:board/src/nolimit/deskless.dart';
import 'package:board/src/nolimit/lent_libraries.dart';
import 'package:board/src/places.dart';
import 'package:board/src/queue/capped.dart';
import 'package:board/src/shell_words.dart';
import 'package:python_compat/python_compat.dart';

const int _killAfter = 5;
const Duration _backstop = Duration(seconds: 10);
const Set<int> _timeoutExits = {124, 137};
const String _capSaid = 'TIME CAP: this capped.sh job was killed at ';
const int _capLines = 10;
const Set<int> _stopped = {-15, 75}; // SIGTERM, and "no slot, try again"
const int _namedLines = 40;
const int _keep = 80;

// pytest's summary, vitest's file line, make's word on what failed.
final RegExp _names = pythonRegExp(
  r'FAILED \S|ERROR \S+\.py\b|\s*FAIL\s+\S|make(\[\d+\])?: \*\*\* ',
);

/// How one step ended.
class Step {
  /// The step [name] ran [command] and ended with [code].
  const new(
    this.name,
    this.command,
    this.code, {
    this.tail = '',
    this.named = '',
    this.seconds = 0,
    this.isCapped = false,
  });

  /// Its short name.
  final String name;

  /// What it ran.
  final String command;

  /// The exit code; null when a limit cut it.
  final int? code;

  /// The last lines.
  final String tail;

  /// The lines before the tail that name a failure.
  final String named;

  /// How long it took.
  final double seconds;

  /// Whether the limit of a Claude session cut it, not its own.
  final bool isCapped;

  /// Whether it is green.
  bool get isPassed => code == 0;

  /// Whether something outside ended it: that says nothing about the repo.
  bool get isStopped => _stopped.contains(code);
}

List<String> _last(List<String> lines, int count) =>
    lines.sublist(max(0, lines.length - count));

/// Runs steps in the worktrees of the night.
class StepRunner {
  /// With the environment [env].
  new(this.env, {LentLibraries? lent, Desktop? desktop})
    : _lent = lent ?? LentLibraries(env),
      _desktop = desktop ?? Desktop(env);

  /// The environment.
  final Map<String, String> env;

  final LentLibraries _lent;
  final Desktop _desktop;

  /// The PATH with the folders of the tools at its end.
  String get _path {
    final have = (outsideVenv(env)['PATH'] ?? '')
        .split(':')
        .where((part) => part.isNotEmpty)
        .toList();
    final known = {
      for (final part in have) part.replaceFirst(RegExp(r'/+$'), ''),
    };
    final wanted = [
      '${env['HOME']}/.local/bin',
      ...['/usr/local/bin', '/usr/bin'],
    ];
    return [
      ...have,
      ...wanted.where((part) => !known.contains(part)),
    ].join(':');
  }

  /// What a step in [folder] gets on top of the environment.
  Future<Map<String, String>> namesFor(String folder) async {
    final path = _path;
    return {
      // In a Claude session the pool of that session holds them.
      if ((env['CLAUDE_CODE_SESSION_ID'] ?? '').isEmpty) ...poolOf(folder),
      'CAP_MEM': '4G',
      'PATH': path,
      ...await _lent.names(),
      ...await _desktop.names(path),
      'CAP_CPU_PCT': '50',
    };
  }

  /// Runs [command] in [folder] and cuts it after [limit].
  Future<Step> run(
    String name,
    String command,
    String folder,
    Duration limit,
  ) => withTemp(env, (temp) async {
    final output = '$temp/output';
    File(output).createSync();
    final seconds = pythonGeneral(limit.inMilliseconds / 1000);
    final own = await namesFor(folder);
    final clock = Stopwatch()..start();
    final code = await runCapped(
      'timeout -k $_killAfter $seconds bash -c ${shellQuote(command)}',
      folder: folder,
      limit: limit + _backstop,
      output: output,
      env: env,
      own: own,
    );
    final took = clock.elapsed;
    final lines = pythonSplitLines(
      utf8.decode(File(output).readAsBytesSync(), allowMalformed: true),
    );
    final isCapped =
        code != 0 &&
        _last(lines, _capLines).any((line) => line.startsWith(_capSaid));
    final isCut =
        _timeoutExits.contains(code) &&
        took >= limit - const Duration(seconds: 1);
    final before = lines
        .sublist(0, max(0, lines.length - _keep))
        .where((line) => _names.matchAsPrefix(line) != null)
        .toList();
    return Step(
      name,
      command,
      isCapped || isCut ? null : code,
      tail: pythonStrip(_last(lines, _keep).join('\n')),
      named: _last(before, _namedLines).join('\n'),
      seconds: (took.inMilliseconds / 100).round() / 10,
      isCapped: isCapped,
    );
  });
}

/// Runs one command of a repo as a step, under limits. Python:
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
// Between what a lister wrote to stderr (the build queue's "waiting for build
// lock") and its stdout.
const String _listed = "== the lister's own lines ==";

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

  /// The same with the name [other].
  Step renamed(String other) => Step(
    other,
    command,
    code,
    tail: tail,
    named: named,
    seconds: seconds,
    isCapped: isCapped,
  );

  /// Whether a limit cut it.
  bool get isSlow => code == null;

  /// Whether it is green.
  bool get isPassed => code == 0;

  /// Whether something outside ended it: that says nothing about the repo.
  bool get isStopped => _stopped.contains(code);
}

List<String> _last(List<String> lines, int count) =>
    lines.sublist(max(0, lines.length - count));

/// [command] with its stdout last, below a mark: a step has one output.
String _asLister(String command) =>
    'listed=\$($command\n); code=\$?; echo ${shellQuote(_listed)}; '
    "printf '%s\\n' \"\$listed\"; exit \$code";

/// Runs steps in the worktrees of the board.
class StepRunner {
  /// With the environment [env]. A step gets [processor] percent of the CPU,
  /// and its last [keep] lines stay.
  new(
    this.env, {
    this.processor = 50,
    this.keep = 80,
    LentLibraries? lent,
    Desktop? desktop,
  }) : _lent = lent ?? LentLibraries(env),
       _desktop = desktop ?? Desktop(env);

  /// The environment.
  final Map<String, String> env;

  /// The most a step gets of the CPU, in percent.
  final int processor;

  /// How many lines of its output stay.
  final int keep;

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
      'CAP_CPU_PCT': '$processor',
    };
  }

  /// Runs [command] in [folder] and cuts it after [limit].
  ///
  /// With [lists] the command prints commands: when it is green, the tail is
  /// its stdout alone, and a note of the build queue never runs as a command.
  Future<Step> run(
    String name,
    String command,
    String folder,
    Duration limit, {
    int? keep,
    bool lists = false,
  }) => withTemp(env, (temp) async {
    final output = '$temp/output';
    File(output).createSync();
    final seconds = pythonGeneral(limit.inMilliseconds / 1000);
    final own = await namesFor(folder);
    final clock = Stopwatch()..start();
    final code = await runCapped(
      'timeout -k $_killAfter $seconds bash -c '
      '${shellQuote(lists ? _asLister(command) : command)}',
      folder: folder,
      limit: limit + _backstop,
      output: output,
      env: env,
      own: own,
    );
    final took = clock.elapsed;
    var lines = pythonSplitLines(
      utf8.decode(File(output).readAsBytesSync(), allowMalformed: true),
    );
    final isCapped =
        code != 0 &&
        _last(lines, _capLines).any((line) => line.startsWith(_capSaid));
    final isCut =
        _timeoutExits.contains(code) &&
        took >= limit - const Duration(seconds: 1);
    final mark = lists && code == 0 ? lines.indexOf(_listed) : -1;
    if (mark >= 0) lines = lines.sublist(mark + 1);
    final kept = keep ?? this.keep;
    final before = lines
        .sublist(0, max(0, lines.length - kept))
        .where((line) => _names.matchAsPrefix(line) != null)
        .toList();
    return Step(
      name,
      command,
      isCapped || isCut ? null : code,
      tail: pythonStrip(_last(lines, kept).join('\n')),
      named: _last(before, _namedLines).join('\n'),
      seconds: (took.inMilliseconds / 100).round() / 10,
      isCapped: isCapped,
    );
  });
}

import 'dart:io';

import 'package:args/args.dart';
import 'package:board/src/errors/close.dart';
import 'package:board/src/errors/shipmark.dart';
import 'package:board/src/notes/client.dart';
import 'package:board/src/notes/task.dart';
import 'package:board/src/repos.dart';

const String _usage =
    'usage: close_tickets [--root ROOT] [--evidence TEXT] CARD NAME...';

/// `close_tickets CARD NAME...` closes tickets that a session fixed, pushed
/// and deployed. A NAME is the label of a box, or NOTE-INDEX for a section.
Future<void> main(List<String> arguments) async {
  final env = Platform.environment;
  final home = env['TODOIMPL_HOME'] ?? '';
  final parser = ArgParser()
    ..addOption(
      'root',
      help: 'The folder of the board.',
      defaultsTo: home.isEmpty ? '${env['HOME']}/.cache/todoImplementer' : home,
    )
    ..addOption(
      'evidence',
      help: 'What a closed section says.',
      defaultsTo: closeEvidence,
    )
    ..addFlag('help', abbr: 'h', negatable: false);
  final ArgResults asked;
  try {
    asked = parser.parse(arguments);
  } on FormatException catch (error) {
    stderr.writeln('$_usage\n${error.message}');
    exitCode = 2;
    return;
  }
  if (asked.flag('help')) return stdout.writeln('$_usage\n${parser.usage}');
  if (asked.rest case [final card, ...final names] when names.isNotEmpty) {
    final repos = Repos(env);
    try {
      final closing = Closing(
        TodoClient.of(env),
        asked.option('root')!,
        card,
        (repo) => originHead(repos, repo),
      );
      final lines = await closing.close(
        names,
        now: DateTime.now().microsecondsSinceEpoch / 1000000,
        evidence: asked.option('evidence')!,
      );
      stdout.writeln(lines.join('\n'));
    } on CloseError catch (error) {
      stderr.writeln(error);
      exitCode = 1;
    } on TodoError catch (error) {
      stderr.writeln(error);
      exitCode = 1;
    }
    return;
  }
  stderr.writeln('$_usage\nName the card and at least one ticket.');
  exitCode = 2;
}

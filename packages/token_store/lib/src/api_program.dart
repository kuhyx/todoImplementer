/// The command line that answers one request for `/api/tokens`.
library;

import 'dart:io';

import 'package:args/args.dart';
import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/api/panels.dart';
import 'package:token_store/src/api/router.dart';
import 'package:token_store/src/places.dart';

/// Writes `{"status": ..., "body": ...}` for the PATH and the QUERY in
/// [arguments]; 0 also when the status is an error.
int runApi(List<String> arguments) {
  final parser = ArgParser()
    ..addOption(
      'server',
      help: 'the Python package, which has the price table',
      defaultsTo: 'server/todoimpl',
    )
    ..addOption('now', help: 'seconds of the clock, for a test');
  final ArgResults found;
  final double now;
  try {
    found = parser.parse(arguments);
    now =
        double.tryParse(found.option('now') ?? '') ?? secondsOf(DateTime.now());
    if (found.rest.isEmpty || found.rest.length > 2) {
      throw const FormatException('usage: token_api PATH [QUERY]');
    }
  } on FormatException catch (error) {
    stderr.writeln('${error.message}\n${parser.usage}');
    return 2;
  }
  // The folder that stands for / in a test, as in the Python version.
  final root = Platform.environment['TODOIMPL_ROOT'] ?? '';
  final places = Places.here();
  final router = Router(
    store: root.isEmpty
        ? places.store
        : '$root${places.home}/data/token-dashboard/tokens.sqlite',
    board: places.board,
    panels: allPanels(
      home: '$root${places.home}',
      root: root,
      data: found.option('server')!,
    ),
  );
  final (:status, :body) = router.answer(
    found.rest.first,
    found.rest.elementAtOrNull(1) ?? '',
    now,
  );
  stdout.write(pythonJsonEncode({'status': status, 'body': body}));
  return 0;
}

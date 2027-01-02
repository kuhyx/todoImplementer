/// The command line of the pass.
library;

import 'dart:io';
import 'dart:math';

import 'package:args/args.dart';
import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/ingest.dart';
import 'package:token_store/src/places.dart';
import 'package:token_store/src/prices.dart';

/// More is left to read: run it again.
const int kExitPending = 75;

/// The seconds that a pass may read at most. A longer one holds a build slot
/// for more than the minute of the board.
const double kMaxBudget = 45;

/// Runs one pass; 0 when the store is up to date, [kExitPending] when not.
Future<int> runIngest(List<String> arguments) async {
  final parser = ArgParser()
    ..addOption('root', help: 'the transcripts')
    ..addOption('db', help: 'the store')
    ..addOption('report-dir', help: 'the snapshots and the ledger')
    ..addOption(
      'prices',
      help: 'the price table',
      defaultsTo: 'server/todoimpl/tokens/prices.json',
    )
    ..addOption(
      'budget',
      defaultsTo: '40',
      help: 'seconds to read, $kMaxBudget at most',
    );
  final ArgResults found;
  final double budget;
  try {
    found = parser.parse(arguments);
    budget = double.parse(found.option('budget')!);
    if (found.rest.isNotEmpty) {
      throw FormatException('unknown: ${found.rest.join(' ')}');
    }
  } on FormatException catch (error) {
    stderr.writeln('${error.message}\n${parser.usage}');
    return 2;
  }
  final clock = Stopwatch()..start();
  final pass = await ingest(
    Places.here(
      root: found.option('root'),
      store: found.option('db'),
      report: found.option('report-dir'),
    ),
    PriceBook.load(found.option('prices')!),
    Duration(microseconds: (min(budget, kMaxBudget) * 1000000).round()),
  );
  final took = pythonFixed(clock.elapsedMilliseconds / 1000, 1);
  stderr.writeln(
    'token_store: parsed ${pass.parsed} files, refreshed'
    ' ${pass.refreshed} sessions in ${took}s'
    '${pass.isComplete ? '' : ' (more pending: run again)'}',
  );
  return pass.isComplete ? 0 : kExitPending;
}

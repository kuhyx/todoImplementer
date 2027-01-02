/// The command line that compares the store with a snapshot of the audit.
/// Python: `tokens/check_window.py`.
///
/// The dollars per day of a snapshot are for the time between its first and
/// its last priced call, not for its whole window; so they are here.
library;

import 'dart:io';
import 'dart:math';

import 'package:args/args.dart';
import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/limits.dart';
import 'package:token_store/src/files.dart';
import 'package:token_store/src/history.dart';
import 'package:token_store/src/places.dart';
import 'package:token_store/src/record.dart';

const double _tolerance = 0.01;
const double _day = 86400;
const double _shortest = 60;

Map<String, double> _measure(Database db, double since, double until) {
  final row = db.select(
    'SELECT SUM(usd), COUNT(*), MIN(ts), MAX(ts) FROM turns'
    ' WHERE ts BETWEEN ? AND ?',
    [since, until],
  ).single;
  double at(int column) => (row.columnAt(column) as num? ?? 0).toDouble();
  final days = max(at(3) - at(2), _shortest) / _day;
  return {'usd_total': at(0), 'usd_per_day': at(0) / days, 'calls': at(1)};
}

String _money(double value) {
  final [whole, cents] = pythonFixed(value, 2).split('.');
  return '${withCommas(int.parse(whole))}.$cents';
}

/// Writes a line for each number; 0 when all are within 1%, else 1.
int runCheck(List<String> arguments) {
  final parser = ArgParser()
    ..addOption('db', help: 'the store')
    ..addOption('report-dir', help: 'the snapshots and the ledger')
    ..addOption('snapshot', help: 'the name of a snapshot, without .json');
  final ArgResults found;
  try {
    found = parser.parse(arguments);
    if (found.rest.isNotEmpty) {
      throw FormatException('unknown: ${found.rest.join(' ')}');
    }
  } on FormatException catch (error) {
    stderr.writeln('${error.message}\n${parser.usage}');
    return 2;
  }
  final places = Places.here(
    store: found.option('db'),
    report: found.option('report-dir'),
  );
  final name =
      found.option('snapshot') ?? snapshotsOf(places.report).lastOrNull?.stem;
  final snapshot = readObject('${places.report}/history/$name.json');
  if (snapshot == null || !File(places.store).existsSync()) {
    stderr.writeln('missing snapshot or store ($name, ${places.store})');
    return 1;
  }
  double number(String part, String field) =>
      ((snapshot[part]! as Json)[field]! as num).toDouble();
  final db = sqlite3.open(places.store, mode: OpenMode.readOnly);
  final Map<String, double> measured;
  try {
    measured = _measure(
      db,
      number('window', 'since'),
      number('window', 'until'),
    );
  } finally {
    db.close();
  }
  var isSame = true;
  for (final MapEntry(:key, :value) in measured.entries) {
    final want = number('metrics', key);
    final drift = want == 0 ? 0.0 : (value - want).abs() / want;
    final isNear = drift <= _tolerance;
    isSame = isSame && isNear;
    stdout.writeln(
      '$key: store ${_money(value)} vs snapshot ${_money(want)}'
      ' (${pythonFixed(drift * 100, 2)}%) ${isNear ? 'OK' : 'FAIL'}',
    );
  }
  return isSame ? 0 : 1;
}

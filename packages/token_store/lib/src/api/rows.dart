/// Reads and orders the rows that the panels make.
library;

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/overview.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

/// The [rows] with the highest number in [names] first; the second name
/// decides between equal ones, and so on.
List<Json> falling(Iterable<Json> rows, List<String> names) =>
    sortedBy(rows, (a, b) => compareFalling(a, b, names));

/// The order of [falling].
int compareFalling(Json a, Json b, List<String> names) {
  for (final name in names) {
    final found = (b[name]! as num).compareTo(a[name]! as num);
    if (found != 0) return found;
  }
  return 0;
}

/// The values of [map] in the order of its names.
Iterable<MapEntry<String, V>> byName<V>(Map<String, V> map) =>
    sortedBy(map.entries, (a, b) => compareByCodePoint(a.key, b.key));

/// The sum of the whole numbers [name] of [rows].
int countOf(Iterable<Json> rows, String name) =>
    rows.fold(0, (sum, row) => sum + (row[name]! as int));

/// The sum of the amounts [name] of [rows].
double amountOf(Iterable<Json> rows, String name) =>
    pythonSum(rows.map((row) => (row[name]! as num).toDouble()));

/// What the calls in [filters] cost.
double spentIn(Database db, Filters filters) =>
    db
            .select(
              'SELECT COALESCE(SUM(usd), 0.0) FROM turns WHERE$kTurnsClause',
              filters.values,
            )
            .single
            .columnAt(0)
        as double;

/// Days, sessions and calls that cost far more than usual. Python:
/// `tokens_api/anomalies_tokens.py`, `anomalies_tokens_rules.py`,
/// `tools_loops.py`.
library;

import 'dart:math';

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/captions.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/overview.dart';
import 'package:token_store/src/api/query.dart';
import 'package:token_store/src/api/rows.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

/// A session over this many dollars is expensive, when the query names none.
const double _over = 20;

/// A day is held against the middle of so many days before it.
const int _before = 7;

/// More than so many equal calls are a loop.
const int _repeats = 2;

const Set<String> _polling = {
  'sleep', 'watch', 'until', 'while', 'timeout', 'monitor', //
};
const Set<String> _checks = {
  'pytest', 'vitest', 'jest', 'eslint', 'ruff', 'mypy', 'pylint', //
  'pre-commit', 'shellcheck', 'prettier', 'tsc', 'lint', 'test', 'check',
  'analyze', 'coverage',
};
final RegExp _gaps = pythonRegExp(r'[^\w.-]+');

/// What kind of work the calls of [family] are; null for none of these.
String? categoryOf(String family) {
  final text = family.toLowerCase();
  final words = text.split(_gaps).where((word) => word.isNotEmpty).toList();
  if (words.isEmpty) return null;
  if (_polling.contains(words.first) || text.contains('poll')) return 'polling';
  if (words.any(_checks.contains)) return 'lint-test';
  return words.first == 'git' ? 'vcs' : null;
}

/// The days of [daily] from [start] to [last] that cost more than twice the
/// middle one of the week before, the highest first.
List<Json> spikesOf(Map<String, double> daily, String start, String last) {
  final (first, end) = (Day.parse(start), Day.parse(last));
  String name(int offset) => DateTime.utc(
    first.year,
    first.month,
    first.day + offset,
  ).toIso8601String().substring(0, 10);
  final count = DateTime.utc(
    end.year,
    end.month,
    end.day,
  ).difference(DateTime.utc(first.year, first.month, first.day)).inDays;
  final rows = <Json>[];
  for (var at = 0; at <= count; at++) {
    final usd = daily[name(at)] ?? 0;
    final week = [
      for (var back = 1; back <= _before; back++) daily[name(at - back)] ?? 0.0,
    ]..sort();
    final middle = week[_before ~/ 2];
    if (middle <= 0 || usd <= 2 * middle) continue;
    rows.add({
      'day': name(at),
      'usd': usd,
      'median_usd': middle,
      'ratio': usd / middle,
    });
  }
  return falling(rows, const ['ratio']);
}

List<Json> _spikes(Database db, Filters filters) {
  final daily = <String, double>{
    for (final row in db.select(
      'SELECT day, SUM(usd) FROM turns WHERE$kTurnsClause GROUP BY day',
      [filters.since - _before * 86400, filters.until, ...filters.rest],
    ))
      row.columnAt(0) as String: (row.columnAt(1) as num).toDouble(),
  };
  return spikesOf(daily, dayOf(filters.since), dayOf(filters.until));
}

List<Json> _expensive(Database db, Filters filters, double over) {
  final about = {
    for (final row in db.select('SELECT key, title, cwd FROM session_summary'))
      row.columnAt(0): (title: row.columnAt(1), cwd: row.columnAt(2)),
  };
  return [
    for (final row in db.select(
      'SELECT main_key, MIN(day), SUM(usd), COUNT(*) FROM turns'
      ' WHERE$kTurnsClause GROUP BY main_key HAVING SUM(usd) > ?'
      ' ORDER BY SUM(usd) DESC',
      [...filters.values, over],
    ))
      {
        'key': row.columnAt(0),
        'title': about[row.columnAt(0)]?.title ?? '',
        'cwd': about[row.columnAt(0)]?.cwd ?? '',
        'day': row.columnAt(1),
        'usd': row.columnAt(2),
        'calls': row.columnAt(3),
      },
  ];
}

/// The same call made again and again in a session, the dearest first.
List<Json> loopsIn(Database db, Filters filters) => sortedBy(
  [
    for (final row in db.select(
      'SELECT key, MIN(name) AS name, MIN(target) AS target,'
      ' COUNT(*) AS repeats, SUM(create_usd + carry_usd) AS cost_usd'
      ' FROM calls WHERE$kTurnsClause GROUP BY key, sig HAVING COUNT(*) > ?',
      [...filters.values, _repeats],
    ))
      {...row, 'cost_usd': row['cost_usd'] ?? 0.0},
  ],
  (a, b) {
    final found = (b['cost_usd']! as num).compareTo(a['cost_usd']! as num);
    return found != 0
        ? found
        : (b['repeats']! as int).compareTo(a['repeats']! as int);
  },
);

List<Json> _categories(Database db, Filters filters) {
  final cells = <(String, String), (int, double)>{};
  for (final row in db.select(
    'SELECT main_key, family, COUNT(*), SUM(create_usd + carry_usd)'
    ' FROM calls AS c WHERE$kTurnsClause GROUP BY main_key, family',
    filters.values,
  )) {
    final kind = categoryOf(row.columnAt(1) as String? ?? '');
    if (kind == null) continue;
    final cell = (row.columnAt(0) as String, kind);
    final (calls, usd) = cells[cell] ?? (0, 0.0);
    cells[cell] = (
      calls + (row.columnAt(2) as int),
      usd + (row.columnAt(3) as num? ?? 0),
    );
  }
  return sortedBy(
    [
      for (final MapEntry(key: (key, kind), value: (calls, usd))
          in cells.entries)
        {'key': key, 'category': kind, 'calls': calls, 'cost_usd': usd},
    ],
    (a, b) {
      final found = (b['cost_usd']! as num).compareTo(a['cost_usd']! as num);
      return found != 0
          ? found
          : compareByCodePoint(a['key']! as String, b['key']! as String);
    },
  );
}

List<Json> _totals(List<Json> rows) {
  final kinds = <Object?, (int, double)>{};
  for (final row in rows) {
    final (calls, usd) = kinds[row['category']] ?? (0, 0.0);
    kinds[row['category']] = (
      calls + (row['calls']! as int),
      usd + (row['cost_usd']! as num),
    );
  }
  return falling(
    [
      for (final MapEntry(:key, value: (calls, usd)) in kinds.entries)
        {'category': key, 'calls': calls, 'cost_usd': usd},
    ],
    const ['cost_usd'],
  );
}

/// The panel.
Json anomalies(Database db, Filters filters) {
  final named = pythonFloatOf(parseQuery(filters.query)['over']?.first);
  final over = named == null || !named.isFinite ? _over : max<double>(0, named);
  final spikes = _spikes(db, filters);
  final expensive = _expensive(db, filters, over);
  final loops = loopsIn(db, filters);
  final categories = _categories(db, filters);
  return {
    'caption': kAnomaliesTokens,
    'over': over,
    'totals': {
      'spikes': spikes.length,
      'expensive': expensive.length,
      'loops': loops.length,
      'expensive_usd': pythonSum([
        for (final row in expensive) (row['usd']! as num).toDouble(),
      ]),
    },
    'spikes': spikes,
    'expensive': expensive,
    'loops': loops,
    'categories': categories,
    'category_totals': _totals(categories),
  };
}

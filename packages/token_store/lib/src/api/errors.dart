/// The errors of the API and of the tools. Python: `tokens_api/errors.py`.
library;

import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/captions.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/overview.dart';
import 'package:token_store/src/api/rows.dart';
import 'package:token_store/src/record.dart';

const String _limit = 'rate_limit';

List<Json> _rows(Database db, Filters filters, String statement) => [
  for (final row in db.select(statement, filters.values)) {...row},
];

List<Json> _daily(Database db, Filters filters) {
  final days = <String, Json>{};
  for (final row in [
    ..._rows(
      db,
      filters,
      'SELECT day,'
      " SUM(CASE WHEN kind = 'api_error' THEN count ELSE 0 END) AS api_errors,"
      " SUM(CASE WHEN kind = 'api_error' AND name = '$_limit'"
      ' THEN count ELSE 0 END) AS rate_limits,'
      " SUM(CASE WHEN kind = 'interrupt' THEN count ELSE 0 END) AS interrupts"
      ' FROM marks WHERE$kTurnsClause'
      " AND kind IN ('api_error', 'interrupt') GROUP BY day",
    ),
    ..._rows(
      db,
      filters,
      'SELECT day, COUNT(*) AS calls, SUM(is_error) AS tool_errors'
      ' FROM calls WHERE$kTurnsClause GROUP BY day',
    ),
  ]) {
    (days[row['day']! as String] ??= {
      for (final name in const [
        'day', 'api_errors', 'rate_limits', 'interrupts', 'calls', //
        'tool_errors',
      ])
        name: 0,
    }).addAll(row);
  }
  return [
    for (final one in byName(days))
      {
        ...one.value,
        'error_rate': ratio(
          one.value['tool_errors']! as int,
          one.value['calls']! as int,
        ),
      },
  ];
}

Json _totals(List<Json> daily, List<Json> types) {
  final limit = types.where((row) => row['type'] == _limit).firstOrNull;
  final calls = countOf(daily, 'calls');
  final errors = countOf(daily, 'tool_errors');
  return {
    'api_errors': countOf(types, 'count'),
    'rate_limit_hits': limit?['count'] ?? 0,
    'rate_limit_sessions': limit?['sessions'] ?? 0,
    'last_rate_limit_ts': limit?['last_ts'],
    'interrupts': countOf(daily, 'interrupts'),
    'calls': calls,
    'tool_errors': errors,
    'error_rate': ratio(errors, calls),
  };
}

/// The panel.
Json errors(Database db, Filters filters) {
  List<Json> rows(String statement) => _rows(db, filters, statement);
  final types = rows(
    'SELECT name AS type, SUM(count) AS count,'
    ' COUNT(DISTINCT main_key) AS sessions, MAX(ts) AS last_ts FROM marks'
    " WHERE$kTurnsClause AND kind = 'api_error' GROUP BY name"
    ' ORDER BY SUM(count) DESC, name',
  );
  final daily = _daily(db, filters);
  final totals = _totals(daily, types);
  return {
    'caption': kErrors,
    'totals': totals,
    'daily': daily,
    'api_error_types': types,
    'api_errors': rows(
      'SELECT name AS type, detail, SUM(count) AS count, MAX(ts) AS last_ts'
      " FROM marks WHERE$kTurnsClause AND kind = 'api_error'"
      ' GROUP BY name, detail ORDER BY SUM(count) DESC, MAX(ts) DESC',
    ),
    'error_kinds': [
      for (final row in rows(
        'SELECT error_kind, COUNT(*) AS count FROM calls'
        ' WHERE$kTurnsClause AND is_error = 1 GROUP BY error_kind'
        ' ORDER BY COUNT(*) DESC, error_kind',
      ))
        {
          ...row,
          'share': (row['count']! as int) / (totals['tool_errors']! as int),
          'rate': (row['count']! as int) / (totals['calls']! as int),
        },
    ],
    'error_tools': [
      for (final row in rows(
        'SELECT name, family, COUNT(*) AS calls, SUM(is_error) AS errors'
        ' FROM calls WHERE$kTurnsClause GROUP BY name, family'
        ' HAVING SUM(is_error) > 0'
        ' ORDER BY SUM(is_error) DESC, COUNT(*) DESC, name, family',
      ))
        {
          ...row,
          'error_rate': (row['errors']! as int) / (row['calls']! as int),
        },
    ],
    'recent': rows(
      'SELECT ts, key, name, family, target, error_kind FROM calls'
      ' WHERE$kTurnsClause AND is_error = 1 ORDER BY ts DESC',
    ),
  };
}

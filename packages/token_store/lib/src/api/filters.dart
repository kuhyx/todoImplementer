/// What part of the store an answer is about. Python: `tokens_api/db.py`.
library;

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/query.dart';
import 'package:token_store/src/record.dart';

/// The days that an answer covers when the query names none.
const int kDefaultDays = 30;

const Map<String, int> _scopes = {'all': -1, 'main': 0, 'sub': 1};
const int _day = 86400;

/// Dates, folder, family of models, and main sessions or subagents.
class Filters {
  /// From [since] to [until], in seconds.
  const new({
    required this.since,
    required this.until,
    this.cwd = '',
    this.model = '',
    this.scope = 'all',
    this.query = '',
  });

  /// What the query string [raw] asks for at [now].
  factory read(Database db, String raw, double now) {
    final query = parseQuery(raw);
    String first(String name) => query[name]?.first ?? '';
    final window = _snapshot(db, first('window'));
    final end = _start(first('to'));
    final until = window?.$2 ?? (end == null ? now : end + _day - 1);
    final scope = first('scope');
    return Filters(
      since: window?.$1 ?? _start(first('from')) ?? until - kDefaultDays * _day,
      until: until,
      cwd: first('cwd').replaceFirst(RegExp(r'/+$'), ''),
      model: first('model'),
      scope: _scopes.containsKey(scope) ? scope : 'all',
      query: raw,
    );
  }

  static double? _start(String text) {
    final day = Day.tryParse(text);
    return day == null ? null : secondsOf(day.start);
  }

  static (double, double)? _snapshot(Database db, String name) {
    final row = db.select('SELECT since, until FROM snapshots WHERE name = ?', [
      name,
    ]).firstOrNull;
    if (row == null || row.columnAt(0) == null) return null;
    return (
      (row.columnAt(0) as num).toDouble(),
      (row.columnAt(1) as num).toDouble(),
    );
  }

  /// The first second.
  final double since;

  /// The last second.
  final double until;

  /// This folder and all in it; empty for all.
  final String cwd;

  /// A family of models; empty for all.
  final String model;

  /// `all`, `main` or `sub`.
  final String scope;

  /// The whole query string, for what only one panel asks.
  final String query;

  /// The folder, for `(? = '' OR cwd = ? OR cwd LIKE ? || '/%')`.
  List<Object?> get folder => [cwd, cwd, cwd];

  /// The values after the dates in the clause that the panels share.
  List<Object?> get rest => [
    ...folder,
    ...[model, model],
    ...[_scopes[scope], _scopes[scope]],
  ];

  /// The same dates and folder, with every model and every session.
  Filters get unscoped =>
      Filters(since: since, until: until, cwd: cwd, query: query);

  /// The values of the clause that the panels share.
  List<Object?> get values => [since, until, ...rest];

  /// As the app reads it.
  Json get json => {
    'since': since,
    'until': until,
    'cwd': cwd,
    'model': model,
    'scope': scope,
  };
}

/// A value of the table `meta`.
String? metaOf(Database db, String key) => db
    .select('SELECT value FROM meta WHERE key = ?', [key])
    .firstOrNull
    ?.columnAt(0)
    ?.toString();

/// An object in the table `meta`.
Json? metaObject(Database db, String key) {
  final text = metaOf(db, key);
  return text == null || text.isEmpty ? null : objectOf(pythonJsonDecode(text));
}

/// [part] of [whole]; null without a whole.
double? ratio(num part, num whole) => whole == 0 ? null : part / whole;

/// The Monday of the week of [day], both as `2027-01-02`.
String mondayOf(String day) {
  final found = Day.parse(day);
  final monday = DateTime.utc(
    found.year,
    found.month,
    found.day - found.weekday + 1,
  );
  return '${Day(monday.year, monday.month, monday.day)}';
}

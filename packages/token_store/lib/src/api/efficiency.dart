/// What a finished session, a commit that stays and an estimated call cost in
/// each week. Python: `tokens_api/efficiency.py`, `efficiency_weeks.py`.
library;

import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/captions.dart';
import 'package:token_store/src/api/efficiency_notes.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/overview.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

/// So long a commit has to stay before it counts as survived.
const int _survivalWindow = 14 * 86400;

/// A session with what its turns inside the filters cost.
typedef _Spent = ({String key, String week, double usd, String? tag});

String _week(double stamp) => mondayOf(dayOf(stamp));

List<_Spent> _sessions(Database db, Filters filters) {
  final spend = <String, double>{
    for (final row in db.select(
      'SELECT main_key, SUM(usd) FROM turns WHERE$kTurnsClause'
      ' GROUP BY main_key',
      filters.values,
    ))
      row.columnAt(0) as String: (row.columnAt(1) as num).toDouble(),
  };
  return [
    for (final row in db.select(
      'SELECT key, first_ts, final_tag FROM session_summary',
    ))
      if (spend[row.columnAt(0)] case final usd?)
        (
          key: row.columnAt(0) as String,
          week: _week((row.columnAt(1) as num).toDouble()),
          usd: usd,
          tag: row.columnAt(2) as String?,
        ),
  ];
}

/// Numbers by week and name, every week with the same names.
class _Weeks {
  new(this._names);

  final List<String> _names;
  final Map<String, Map<String, num>> _weeks = {};

  Map<String, num> operator [](String week) =>
      _weeks[week] ??= {for (final name in _names) name: 0};

  List<Json> rows(Json Function(String name, Map<String, num> week) more) => [
    for (final name in _weeks.keys.toList()..sort())
      {..._weeks[name]!, 'week': name, ...more(name, _weeks[name]!)},
  ];
}

void _add(Map<String, num> week, String name, [num value = 1]) =>
    week[name] = week[name]! + value;

List<Json> _done(List<_Spent> rows) {
  final weeks = _Weeks(const ['done', 'other', 'untagged', 'usd_tagged']);
  for (final (key: _, week: name, :usd, :tag) in rows) {
    final week = weeks[name];
    if (tag == null) {
      _add(week, 'untagged');
      continue;
    }
    _add(week, 'usd_tagged', usd);
    _add(week, tag == 'DONE' ? 'done' : 'other');
  }
  return weeks.rows(
    (_, week) => {
      'usd_per_done': ratio(week['usd_tagged']!, week['done']!),
      'done_share': ratio(week['done']!, week['done']! + week['other']!),
    },
  );
}

List<Json> _commits(Database db, List<_Spent> rows, double now) {
  final keys = <String>{};
  final usd = <String, double>{};
  for (final row in rows) {
    keys.add(row.key);
    usd[row.week] = (usd[row.week] ?? 0) + row.usd;
  }
  final weeks = _Weeks(const ['survived', 'lost', 'pending', 'unknown']);
  for (final row in db.select(
    'SELECT c.key, c.ts, v.verdict FROM session_commits c'
    ' LEFT JOIN commit_verdicts v ON v.sha = c.sha',
  )) {
    if (!keys.contains((row.columnAt(0) as String).split('/').first)) continue;
    final at = (row.columnAt(1) as num).toDouble();
    _add(weeks[_week(at)], switch (row.columnAt(2)) {
      'survived' => 'survived',
      'churned' || 'reverted' => 'lost',
      'pending' => 'pending',
      null when now - at < _survivalWindow => 'pending',
      _ => 'unknown',
    });
  }
  return weeks.rows(
    (name, week) => {
      'usd': usd[name] ?? 0.0,
      'usd_per_survivor': ratio(usd[name] ?? 0, week['survived']!),
    },
  );
}

List<Json> _estimate(Database db, List<_Spent> rows) {
  final calls = <String, num>{
    for (final row in db.select('SELECT session_id, est_calls FROM estimates'))
      row.columnAt(0) as String: row.columnAt(1) as num,
  };
  final weeks = _Weeks(const ['usd', 'est_calls', 'n']);
  for (final row in rows) {
    final estimate = calls[row.key];
    if (estimate == null) continue;
    final week = weeks[row.week];
    _add(week, 'usd', row.usd);
    _add(week, 'est_calls', estimate);
    _add(week, 'n');
  }
  return weeks.rows(
    (_, week) => {'usd_per_unit': ratio(week['usd']!, week['est_calls']!)},
  );
}

/// The panel; [home] is the folder of the user.
Json efficiency(Database db, Filters filters, String home) {
  final rows = _sessions(db, filters);
  final notes = readNotes(home);
  return {
    'captions': kEfficiencyCaptions,
    'filtered_by':
        'date range, cwd, model, scope '
        "(a session's spend = its matching turns)",
    'done': _done(rows),
    'commits': _commits(db, rows, filters.until),
    'estimate': _estimate(db, rows),
    'notes': notes,
    'notes_weekly': notesByWeek(notes, filters.since, filters.until),
  };
}

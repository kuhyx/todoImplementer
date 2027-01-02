/// How near the estimates of a task's size were. Python:
/// `tokens_api/estimator.py`.
library;

import 'dart:math';

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/captions.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/overview.dart';
import 'package:token_store/src/api/rows.dart';
import 'package:token_store/src/api/spread.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

const String _filteredBy =
    'sessions: date, cwd, model and scope (on their API calls);'
    ' gate-miss events: date range only (they carry no session, cwd or model)';

/// More than twice the estimate, or less than half of it, is a miss.
String _miss(int estimate, int actual) => actual > 2 * estimate
    ? 'over'
    : actual < 0.5 * estimate
    ? 'under'
    : '';

double _distance(Json row) {
  final found = row['ratio'] as double?;
  return found == null ? double.infinity : max(found, 1 / found);
}

List<Json> _sessions(Database db, Filters filters) {
  final titles = {
    for (final row in db.select('SELECT key, title FROM session_summary'))
      row['key']: row['title'],
  };
  final rows = <Json>[];
  for (final row in db.select(
    'SELECT e.session_id, e.est_calls, COUNT(*), SUM(usd), MIN(ts), MIN(cwd)'
    ' FROM estimates e JOIN turns ON main_key = e.session_id'
    ' WHERE$kTurnsClause GROUP BY e.session_id',
    filters.values,
  )) {
    final [key, estimate as int, actual as int, usd, first, cwd] = row.values;
    rows.add({
      'session_id': key,
      'title': titles[key] ?? '',
      'cwd': cwd,
      'first_ts': first,
      'est_calls': estimate,
      'actual_calls': actual,
      'ratio': ratio(actual, estimate),
      'miss': _miss(estimate, actual),
      'usd': usd,
    });
  }
  return sortedBy(rows, (a, b) {
    final found = _distance(b).compareTo(_distance(a));
    return found != 0
        ? found
        : compareByCodePoint(
            a['session_id']! as String,
            b['session_id']! as String,
          );
  });
}

(List<Json>, List<Json>) _events(Database db, Filters filters) {
  final groups = <(String, Object?), Json>{};
  final daily = <String, int>{};
  for (final row in db.select(
    "SELECT ts, kind, detail FROM events WHERE source = 'task-size-miss'"
    ' AND ts BETWEEN ? AND ? ORDER BY ts',
    [filters.since, filters.until],
  )) {
    final day = dayOf((row['ts'] as num).toDouble());
    final group = groups[(day, row['kind'])] ??= {
      'day': day,
      'kind': row['kind'],
      'count': 0,
    };
    group['count'] = (group['count']! as int) + 1;
    group['example'] = row['detail'];
    daily[day] = (daily[day] ?? 0) + 1;
  }
  final rows = sortedBy(groups.values, (a, b) {
    final found = (b['day']! as String).compareTo(a['day']! as String);
    return found != 0 ? found : compareFalling(a, b, const ['count']);
  });
  return (
    rows,
    [
      for (final one in byName(daily)) {'day': one.key, 'count': one.value},
    ],
  );
}

/// The panel.
Json estimator(Database db, Filters filters) {
  final sessions = _sessions(db, filters);
  final (events, daily) = _events(db, filters);
  double? share(String miss) => ratio(
    sessions.where((row) => row['miss'] == miss).length,
    sessions.length,
  );
  return {
    'caption': kEstimator,
    'filtered_by': _filteredBy,
    'totals': {
      'sessions': sessions.length,
      'within_share': share(''),
      'over_share': share('over'),
      'under_share': share('under'),
      'median_ratio': medianOf([
        for (final row in sessions) ?row['ratio'] as double?,
      ]),
      'gate_misses': countOf(daily, 'count'),
      'predicted_fits': countOf(
        events.where((row) => row['kind'] == 'predicted-fits'),
        'count',
      ),
    },
    'sessions': sessions,
    'events': events,
    'events_daily': daily,
  };
}

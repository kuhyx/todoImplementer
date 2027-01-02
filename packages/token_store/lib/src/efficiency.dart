/// Three trends by week that need no model: dollars for each session that
/// ended in DONE, for each commit that survived, and for each call that the
/// task-size estimate foresaw.
///
/// A failed or parked session counts against the done ones. One without a tag
/// is from before the tags and only counted.
library;

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/record.dart';
import 'package:token_store/src/schema.dart';
import 'package:token_store/src/survival.dart';

typedef _Cost = ({String key, String week, double usd, String? tag});

/// The Monday of the local week that [stamp] is in.
String weekOf(double stamp) {
  final day = dayOfSeconds(stamp);
  return day == null ? '' : '${day - (day.weekday - 1)}';
}

double? _ratio(num part, num whole) => whole == 0 ? null : part / whole;

/// The weeks in their order, each with its sums and what [rest] makes of them.
List<Json> _inOrder<T>(
  Map<String, T> weeks,
  Json Function(String week, T sums) rest,
) => [
  for (final week in weeks.keys.toList()..sort()) rest(week, weeks[week] as T),
];

class _Done {
  int done = 0;
  int other = 0;
  int untagged = 0;
  double usd = 0;
}

List<Json> _doneByWeek(List<_Cost> rows) {
  final weeks = <String, _Done>{};
  for (final (key: _, :week, :usd, :tag) in rows) {
    final sums = weeks.putIfAbsent(week, _Done.new);
    if (tag == null) {
      sums.untagged++;
      continue;
    }
    sums.usd += usd;
    tag == 'DONE' ? sums.done++ : sums.other++;
  }
  return _inOrder(
    weeks,
    (week, sums) => {
      'done': sums.done,
      'other': sums.other,
      'untagged': sums.untagged,
      'usd_tagged': sums.usd,
      'week': week,
      'usd_per_done': _ratio(sums.usd, sums.done),
      'done_share': _ratio(sums.done, sums.done + sums.other),
    },
  );
}

List<Json> _commitsByWeek(
  Iterable<(String week, String verdict)> verdicts,
  Map<String, double> spent,
) {
  final weeks = <String, Map<String, int>>{};
  for (final (week, verdict) in verdicts) {
    final sums = weeks.putIfAbsent(
      week,
      () => {'survived': 0, 'lost': 0, 'pending': 0, 'unknown': 0},
    );
    final name = switch (verdict) {
      'survived' || 'pending' => verdict,
      _ when kFinalVerdicts.contains(verdict) => 'lost',
      _ => 'unknown',
    };
    sums[name] = sums[name]! + 1;
  }
  return _inOrder(weeks, (week, sums) {
    final usd = spent[week] ?? 0.0;
    return {
      ...sums,
      'week': week,
      'usd': usd,
      'usd_per_survivor': _ratio(usd, sums['survived']!),
    };
  });
}

class _Estimate {
  double usd = 0;
  int calls = 0;
  int sessions = 0;
}

List<Json> _estimatesByWeek(List<_Cost> rows, Map<String, int> estimates) {
  final weeks = <String, _Estimate>{};
  for (final row in rows) {
    final calls = estimates[row.key];
    if (calls == null) continue;
    weeks.putIfAbsent(row.week, _Estimate.new)
      ..usd += row.usd
      ..calls += calls
      ..sessions += 1;
  }
  return _inOrder(
    weeks,
    (week, sums) => {
      'usd': sums.usd,
      'est_calls': sums.calls,
      'n': sums.sessions,
      'week': week,
      'usd_per_unit': _ratio(sums.usd, sums.calls),
    },
  );
}

/// Builds the three trends again, as they are at [now].
void refreshEfficiency(Database db, double now) {
  final rows = <_Cost>[
    for (final row in db.select(
      'SELECT key, first_ts, usd, final_tag FROM session_summary',
    ))
      (
        key: row['key'] as String,
        week: weekOf(row['first_ts'] as double),
        usd: row['usd'] as double,
        tag: row['final_tag'] as String?,
      ),
  ];
  final spent = <String, double>{};
  for (final row in rows) {
    spent[row.week] = (spent[row.week] ?? 0) + row.usd;
  }
  final verdicts = [
    for (final row in db.select(
      'SELECT c.ts, v.verdict FROM session_commits c'
      ' LEFT JOIN commit_verdicts v ON v.sha = c.sha',
    ))
      (
        weekOf(row['ts'] as double),
        row['verdict'] as String? ??
            (now - (row['ts'] as double) < kWindow ? 'pending' : 'unchecked'),
      ),
  ];
  final estimates = {
    for (final row in db.select('SELECT session_id, est_calls FROM estimates'))
      if (row['session_id'] case final String id) id: row['est_calls'] as int,
  };
  final trends = {
    'done': _doneByWeek(rows),
    'commits': _commitsByWeek(verdicts, spent),
    'estimate': _estimatesByWeek(rows, estimates),
  };
  setMeta(db, 'efficiency', pythonJsonEncode(trends));
}

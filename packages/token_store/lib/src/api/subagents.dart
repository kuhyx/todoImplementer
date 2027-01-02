/// What the subagents cost and give back. Python: `tokens_api/subagents.py`,
/// `subagents_routing.py`.
library;

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/captions.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/model_group.dart';
import 'package:token_store/src/api/overview.dart';
import 'package:token_store/src/api/rows.dart';
import 'package:token_store/src/record.dart';

const String _unlinked = '(unlinked)';
const String _spent =
    'WITH t AS (SELECT key, MAX(model) AS model, SUM(usd) AS usd,'
    ' COUNT(*) AS n, SUM(input + cache_read + cache_write + output) AS tok'
    ' FROM turns AS spent WHERE$kTurnsClause AND is_sub = 1 GROUP BY key)'
    ' SELECT t.key, l.agent_type, COALESCE(l.model, t.model) AS model,'
    ' l.description, t.usd, t.n, t.tok, l.wall_s, l.active_s'
    ' FROM t LEFT JOIN subagent_link AS l ON l.sub_key = t.key';
const String _started =
    "SELECT c.main_key || '/agent-' || a.agent_id AS sub_key, c.key, c.day,"
    ' c.target, c.result_tokens'
    ' FROM (SELECT key, main_key, ts, day, target, result_tokens FROM calls'
    " WHERE name IN ('Agent', 'Task') AND$kTurnsClause) AS c"
    ' LEFT JOIN agent_calls AS a ON a.key = c.key AND a.ts = c.ts';

/// A table, and by what it groups the agents.
const List<String> _tables = ['by_type', 'by_model', 'by_description'];

typedef _Agent = ({List<String> groups, Json row});

List<_Agent> _agents(Database db, Filters filters, List<Row> starts) {
  final returned = <Object?, int>{};
  for (final row in starts) {
    final key = row['sub_key'];
    returned[key] = (returned[key] ?? 0) + ((row['result_tokens'] ?? 0) as int);
  }
  return [
    for (final row in db.select(_spent, filters.values))
      (
        groups: [
          textOr(row['agent_type'], _unlinked),
          groupOf(row['model'] as String),
          textOr(row['description'], _unlinked),
        ],
        row: {
          'key': row['key'],
          'usd': row['usd'],
          'calls': row['n'],
          'wall_s': row['wall_s'] ?? 0.0,
          'active_s': row['active_s'] ?? 0.0,
          'returned_tokens': returned[row['key']] ?? 0,
          'spent_tokens': row['tok'] ?? 0,
        },
      ),
  ];
}

Json _sum(List<Json> rows) {
  final returned = countOf(rows, 'returned_tokens');
  final spent = countOf(rows, 'spent_tokens');
  return {
    'agents': rows.length,
    'usd': amountOf(rows, 'usd'),
    'calls': countOf(rows, 'calls'),
    'wall_s': amountOf(rows, 'wall_s'),
    'active_s': amountOf(rows, 'active_s'),
    'returned_tokens': returned,
    'spent_tokens': spent,
    'leverage': ratio(returned, spent),
  };
}

List<Json> _grouped(List<_Agent> agents, int at) {
  final groups = <String, List<Json>>{};
  for (final agent in agents) {
    (groups[agent.groups[at]] ??= []).add(agent.row);
  }
  return falling(
    [
      for (final MapEntry(:key, :value) in byName<List<Json>>(groups))
        {'label': key, ..._sum(value)},
    ],
    const ['usd'],
  );
}

/// How often each arm of a trial came, from the log at [path]; null without it.
List<Json>? _arms(Filters filters, String path) {
  final text = pythonReadText(path);
  if (text == null) return null;
  final counts = <(String, String, String), int>{};
  for (final line in pythonSplitLines(text)) {
    final entry = loadLine(line);
    final when = entry?['ts'];
    final moment = when is String ? pythonInstantOf(when) : null;
    if (entry == null || moment == null) continue;
    final stamp = secondsOf(moment);
    if (stamp < filters.since || stamp > filters.until) continue;
    String of(String name) => pythonStrOf(entry[name] ?? '');
    final arm = (of('arm'), of('class'), of('subagent_type'));
    counts[arm] = (counts[arm] ?? 0) + 1;
  }
  return falling(
    [
      for (final MapEntry(key: (arm, kind, type), value: count)
          in counts.entries)
        {'arm': arm, 'class': kind, 'subagent_type': type, 'count': count},
    ],
    const ['count'],
  );
}

Json _routing(Database db, Filters filters, String home) {
  final kinds = {
    for (final row in db.select(
      'SELECT kind, SUM(count) FROM marks'
      " WHERE kind IN ('hook_run', 'hook_context') AND detail LIKE ?"
      ' AND$kTurnsClause GROUP BY kind',
      ['%agent_model_pretool%', ...filters.values],
    ))
      row.columnAt(0): row.columnAt(1),
  };
  final arms = _arms(filters, '$home/.claude/logs/agent-ab.jsonl');
  final builds = _arms(filters, '$home/.claude/logs/agent-ab-build.jsonl');
  return {
    'hook_runs': kinds['hook_run'] ?? 0,
    'rewrites': kinds['hook_context'] ?? 0,
    'ab': arms ?? const <Json>[],
    'gap': arms == null
        ? "~/.claude/logs/agent-ab.jsonl (the routing hook's A/B arm log) does"
              " not exist yet; only the hook's stored marks are shown."
        : '',
    'ab_build': builds ?? const <Json>[],
    'gap_build': builds == null
        ? '~/.claude/logs/agent-ab-build.jsonl (the build-class A/B log) does'
              ' not exist yet.'
        : '',
  };
}

/// The panel; [home] is the folder of the user.
Json subagents(Database db, Filters filters, String home) {
  final starts = db.select(_started, filters.unscoped.values).toList();
  final agents = _agents(db, filters, starts);
  final rows = [for (final agent in agents) agent.row];
  final usd = {for (final row in rows) row['key']: row['usd']};
  final inWorktree =
      <Json>[
        for (final row in starts)
          if ((row['target'] as String).endsWith('[worktree]') &&
              usd.containsKey(row['sub_key']))
            {
              for (final name in const ['day', 'key', 'target', 'sub_key'])
                name: row[name],
              'usd': usd[row['sub_key']],
            },
      ]..sort((a, b) {
        final found = compareFalling(a, b, const ['usd']);
        return found != 0
            ? found
            : compareByCodePoint(a['day']! as String, b['day']! as String);
      });
  return {
    'caption': kSubagents,
    'totals': {..._sum(rows), 'worktree_agents': inWorktree.length},
    for (final (at, name) in _tables.indexed) name: _grouped(agents, at),
    'worktree': inWorktree,
    'routing': _routing(db, filters.unscoped, home),
  };
}

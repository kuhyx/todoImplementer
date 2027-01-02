/// The sessions, and one of them in full. Python: `tokens_api/sessions.py`.
library;

import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/model_group.dart';
import 'package:token_store/src/api/session_calls.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

/// So many rows the app shows when it asks for no number.
const int kShownSessions = 200;

/// So many rows a search looks at.
const int _most = 5000;

const String _columns =
    'SELECT key, cwd, title, first_ts, last_ts, wall_s, active_s, usd,'
    ' usd_main, usd_sub, calls, prompts, subagents, models, final_tag'
    ' FROM session_summary';

const String _list =
    '$_columns WHERE first_ts BETWEEN ? AND ?'
    " AND (? = '' OR cwd = ? OR cwd LIKE ? || '/%')"
    " AND (? = '' OR has_model_group(models, ?))"
    " AND (? != 'sub' OR subagents > 0)"
    " ORDER BY CASE ? WHEN 'main' THEN usd_main WHEN 'sub' THEN usd_sub"
    ' ELSE usd END DESC LIMIT ?';

Json _session(Row row) => {...row, 'models': regroup(row['models'] as String?)};

/// The panel.
Json sessions(Database db, Filters filters) {
  final scope = filters.scope;
  final spend = switch (scope) {
    'main' => 'usd_main',
    'sub' => 'usd_sub',
    _ => 'usd',
  };
  return {
    'sessions': [
      for (final row in db.select(_list, [
        ...[filters.since, filters.until, ...filters.folder],
        ...[filters.model, filters.model, scope, scope, _most],
      ]))
        {..._session(row), 'usd_scope': row[spend]},
    ],
    'limit': kShownSessions,
    'scope': scope,
  };
}

/// The [rows] by the column [name], without that column.
Map<Object?, List<Json>> _by(ResultSet rows, String name) {
  final out = <Object?, List<Json>>{};
  for (final row in rows) {
    (out[row[name]] ??= []).add({...row}..remove(name));
  }
  return out;
}

/// The session [key]; null when the store has none.
Json? sessionDetail(Database db, String key) {
  final row = db.select('$_columns WHERE key = ?', [key]).firstOrNull;
  if (row == null) return null;
  final subagents = _by(
    db.select(
      'SELECT sub_key AS key, prompt_idx, depth, description, agent_type,'
      ' model, usd, calls, wall_s, active_s FROM subagent_link'
      ' WHERE main_key = ? ORDER BY usd DESC',
      [key],
    ),
    'prompt_idx',
  );
  final tools = _by(
    db.select(
      'SELECT prompt_idx, name, SUM(calls) AS calls,'
      ' SUM(result_tokens) AS result_tokens, SUM(usd) AS usd,'
      ' SUM(carry_usd) AS carry_usd FROM tool_use WHERE key = ?'
      ' GROUP BY prompt_idx, name ORDER BY SUM(usd) DESC',
      [key],
    ),
    'prompt_idx',
  );
  final prompts = [
    for (final row in db.select(
      'SELECT idx, ts, text, usd_own + usd_sub AS usd, usd_own, usd_sub,'
      ' active_s, wall_s, calls FROM prompt_summary WHERE key = ?',
      [key],
    ))
      {
        ...row,
        'subagents': subagents[row['idx']] ?? const <Json>[],
        'tools': [
          for (final tool in tools[row['idx']] ?? const <Json>[])
            {
              ...tool,
              'share': ratio(tool['usd']! as num, row['usd_own'] as num),
            },
        ],
      },
  ];
  return {
    'session': _session(row),
    'prompts': sortedBy(
      prompts,
      (a, b) => (b['usd']! as num).compareTo(a['usd']! as num),
    ),
    'unattributed': subagents[null] ?? const <Json>[],
    ...callStream(db, key),
  };
}

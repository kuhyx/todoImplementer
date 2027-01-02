/// What the hooks of Claude Code cost. Python: `tokens_api/hooks.py`,
/// `hooks_budget.py`.
library;

import 'dart:math';

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/captions.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/overview.dart';
import 'package:token_store/src/api/rows.dart';
import 'package:token_store/src/files.dart';
import 'package:token_store/src/record.dart';

const String _injects = "kind IN ('hook_run', 'hook_context')";
const String _perHook =
    'SELECT name, detail,'
    " SUM(CASE WHEN kind = 'hook_run' THEN count ELSE 0 END),"
    " SUM(CASE WHEN kind = 'hook_run' THEN duration_ms ELSE 0 END),"
    ' SUM(CASE WHEN $_injects THEN tokens ELSE 0 END),'
    ' SUM(CASE WHEN $_injects THEN create_usd ELSE 0 END),'
    ' SUM(CASE WHEN $_injects THEN carry_usd ELSE 0 END),'
    " SUM(CASE WHEN kind = 'hook_block' THEN count ELSE 0 END),"
    " SUM(CASE WHEN kind = 'hook_block' THEN retry_usd ELSE 0 END),"
    " SUM(CASE WHEN kind = 'hook_error' THEN count ELSE 0 END),"
    " SUM(CASE WHEN kind = 'hook_msg' THEN count ELSE 0 END)"
    ' FROM marks WHERE$kTurnsClause'
    " AND kind IN ('hook_run', 'hook_context', 'hook_block', 'hook_error',"
    " 'hook_msg') GROUP BY name, detail";

final RegExp _line = pythonRegExp(
  r'^\s*(\d+(?:\.\d+)?)s\s+(\d+(?:\.\d+)?)s\s+(\S+)\s+(\S+)\s+(.+?)\s*$',
);

Json _hook(Row row) {
  final [
    name,
    script,
    fires as int,
    ms as num?,
    tokens,
    create as num?,
    carry as num?,
    blocks,
    retry as num?,
    errors,
    messages,
  ] = row.values;
  final (made, carried, again) = (create ?? 0.0, carry ?? 0.0, retry ?? 0.0);
  return {
    'hook': name,
    'script': script,
    'fires': fires,
    'runtime_s': (ms ?? 0) / 1000,
    'mean_ms': ratio(ms ?? 0, fires),
    'tokens': tokens ?? 0,
    'create_usd': made,
    'carry_usd': carried,
    'injected_usd': made + carried,
    'blocks': blocks,
    'retry_usd': again,
    'errors': errors,
    'messages': messages,
    'total_usd': made + carried + again,
  };
}

/// What the last check of the run times said, in the file at [path].
(List<Json>, Json) _budget(String path) {
  final text = pythonReadText(path);
  final changed = text == null ? null : changedAt(path);
  final rows = <Json>[];
  for (final line in pythonSplitLines(text ?? '')) {
    final match = _line.firstMatch(line);
    if (match == null) continue;
    final time = double.parse(match[1]!);
    final budget = double.parse(match[2]!);
    rows.add({
      'event': match[4],
      'command': match[5],
      'status': match[3],
      'time_s': time,
      'budget_s': budget,
      'over_s': max<double>(0, time - budget),
    });
  }
  return (
    falling(rows, const ['over_s', 'time_s']),
    {
      'path': path,
      'found': changed != null,
      'mtime': changed,
      'over': rows.where((row) => (row['over_s']! as double) > 0).length,
      'caption': kHooksBudget,
    },
  );
}

/// The panel; [home] is the folder of the user.
Json hooks(Database db, Filters filters, String home) {
  final rows = falling(
    [for (final row in db.select(_perHook, filters.values)) _hook(row)],
    const ['total_usd', 'fires', 'errors'],
  );
  // Python adds these one by one, without what each step rounds away.
  double plain(String name) =>
      rows.fold(0, (sum, row) => sum + (row[name]! as num));
  final (budget, file) = _budget('$home/.claude/state/hook_budget_result.txt');
  return {
    'caption': kHooks,
    'totals': {
      for (final name in const ['fires', 'tokens', 'blocks', 'errors'])
        name: countOf(rows, name),
      for (final name in const [
        'runtime_s', 'injected_usd', 'retry_usd', 'total_usd', //
      ])
        name: plain(name),
      'spend_usd': spentIn(db, filters),
    },
    'daily': [
      for (final row in db.select(
        'SELECT day, SUM(CASE WHEN $_injects'
        ' THEN create_usd + carry_usd ELSE 0 END),'
        " SUM(CASE WHEN kind = 'hook_block' THEN retry_usd ELSE 0 END)"
        ' FROM marks WHERE$kTurnsClause'
        " AND kind IN ('hook_run', 'hook_context', 'hook_block')"
        ' GROUP BY day ORDER BY day',
        filters.values,
      ))
        {
          'day': row.columnAt(0),
          'injected_usd': row.columnAt(1) ?? 0.0,
          'retry_usd': row.columnAt(2) ?? 0.0,
        },
    ],
    'hooks': rows,
    'stop_bounces': [
      for (final row in db.select(
        'SELECT name, detail, SUM(count), SUM(retry_usd) FROM marks'
        " WHERE$kTurnsClause AND kind = 'hook_block'"
        " AND name IN ('Stop', 'SubagentStop') GROUP BY name, detail"
        ' ORDER BY SUM(retry_usd) DESC, SUM(count) DESC',
        filters.values,
      ))
        {
          'hook': row.columnAt(0),
          'script': row.columnAt(1),
          'count': row.columnAt(2),
          'retry_usd': row.columnAt(3) ?? 0.0,
        },
    ],
    'budget': budget,
    'budget_file': file,
  };
}

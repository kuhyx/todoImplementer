/// Each API call of one session: its context, its cost and what it was for.
/// Python: `tokens_api/session_calls.py`.
library;

import 'dart:math';

import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/call_triggers.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

/// The uses of tools by the turn that made them; [starts] are in order.
List<List<ToolCall>> _issued(Database db, String key, List<num> starts) {
  final issued = [for (final _ in starts) <ToolCall>[]];
  // Both lists are in order of time.
  var at = -1;
  for (final row in db.select(
    'SELECT ts, name, family, target, images, result_tokens FROM calls'
    ' WHERE key = ? ORDER BY ts',
    [key],
  )) {
    while (at + 1 < starts.length && starts[at + 1] <= (row['ts'] as num)) {
      at++;
    }
    if (at < 0) continue;
    issued[at].add((
      name: row['name'] as String? ?? '',
      family: row['family'] as String? ?? 'None',
      target: row['target'] as String? ?? 'None',
      hasImages: (row['images'] as int? ?? 0) != 0,
      resultTokens: row['result_tokens'] as int? ?? 0,
    ));
  }
  return issued;
}

List<Json> _classes(List<Json> rows) {
  final total = pythonSum([
    for (final row in rows) (row['usd']! as num).toDouble(),
  ]);
  final classes = <Object?, Map<String, num>>{};
  for (final row in rows) {
    final one = classes[row['trigger']] ??= {
      for (final name in const [
        'calls', 'usd', 'output', 'context', 'accumulated', //
      ])
        name: 0,
    };
    one['calls'] = one['calls']! + 1;
    for (final name in const ['usd', 'output', 'context', 'accumulated']) {
      one[name] = one[name]! + (row[name]! as num);
    }
  }
  return sortedBy([
    for (final MapEntry(:key, :value) in classes.entries)
      {'trigger': key, ...value, 'share': ratio(value['usd']!, total)},
  ], (a, b) => (b['usd']! as num).compareTo(a['usd']! as num));
}

/// The calls of the session or subagent [key], first to last.
Json callStream(Database db, String key) {
  final turns = db.select(
    'SELECT ts, prompt_idx, model, input, cache_write, cache_read, output, usd'
    ' FROM turns WHERE key = ? ORDER BY ts',
    [key],
  );
  final issued = _issued(db, key, [for (final row in turns) row['ts'] as num]);
  final rows = <Json>[];
  var fixed = 0;
  for (final (at, turn) in turns.indexed) {
    int tokens(String name) => turn[name] as int? ?? 0;
    final context =
        tokens('input') + tokens('cache_write') + tokens('cache_read');
    if (at == 0) fixed = context;
    final isFirst =
        at == 0 || turn['prompt_idx'] != turns[at - 1]['prompt_idx'];
    rows.add({
      'idx': at + 1,
      'ts': turn['ts'],
      'prompt_idx': turn['prompt_idx'],
      'model': turn['model'],
      'trigger': isFirst ? kPromptTrigger : triggerOf(issued[at - 1]),
      'context': context,
      'fixed': min(fixed, context),
      'accumulated': max(context - fixed, 0),
      'output': tokens('output'),
      'usd': turn['usd'] ?? 0.0,
    });
  }
  return {'fixed': fixed, 'stream': rows, 'classes': _classes(rows)};
}

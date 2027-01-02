/// How he starts his sessions, and what these cost. Python:
/// `tokens_api/prompt_habits.py`.
library;

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/captions.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/overview.dart';
import 'package:token_store/src/api/rows.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

const String _override = 'override';
const List<String> _tags = ['LONG:', 'OPUS:', 'HERE:', _override, 'SOLVE:'];

/// The length that each group stays under. The store cuts a prompt at 120.
const Map<String, int> _groups = {
  'no prompt': 1,
  '1-20': 21,
  '21-50': 51,
  '51-100': 101,
  '101-119': 120,
  '120 (truncated)': 121,
};

String? _tagOf(String text) {
  final start = pythonStrip(text);
  for (final tag in _tags) {
    if (start.startsWith(tag)) return tag;
    if (tag == _override &&
        firstOf(start, tag.length).toLowerCase() == _override) {
      return tag;
    }
  }
  return null;
}

/// The panel; [home] is the folder of the user.
Json promptHabits(Database db, Filters filters, String home) {
  final cost = {
    for (final row in db.select(
      'SELECT main_key, SUM(usd) FROM turns WHERE$kTurnsClause'
      ' GROUP BY main_key ORDER BY SUM(usd) DESC',
      filters.values,
    ))
      row.columnAt(0) as String: (row.columnAt(1) as num).toDouble(),
  };
  final opening = <String, String>{};
  final tagged = <String, List<String>>{};
  for (final row in db.select(
    'SELECT key, idx, ts, text FROM prompts ORDER BY key, idx',
  )) {
    final key = row['key'] as String;
    if (!cost.containsKey(key)) continue;
    final text = textOr(row['text']);
    if (text.isNotEmpty && !text.startsWith('/')) opening[key] ??= text;
    final tag = _tagOf(text);
    final stamp = row['ts'] as num;
    if (tag != null && stamp >= filters.since && stamp <= filters.until) {
      (tagged[tag] ??= []).add(key);
    }
  }
  final sessions = falling(
    [
      for (final MapEntry(:key, :value) in cost.entries)
        {
          'key': key,
          'prompt': opening[key] ?? '',
          'length': lengthOf(opening[key] ?? ''),
          'usd': value,
        },
    ],
    const ['usd'],
  );
  final groups = {for (final name in _groups.keys) name: <double>[]};
  for (final row in sessions) {
    final length = row['length']! as int;
    final name = _groups.entries.firstWhere((group) => length < group.value);
    groups[name.key]!.add(row['usd']! as double);
  }
  final folders = <Object?, Object?>{
    for (final row in db.select('SELECT key, cwd FROM session_summary'))
      row['key']: row['cwd'],
  };
  final atHome = [
    for (final MapEntry(:key, :value) in cost.entries)
      if (folders[key] == home) value,
  ];
  final usdAtHome = pythonSum(atHome);
  return {
    'caption': kPromptHabits,
    'sessions': sessions,
    'length_buckets': [
      for (final MapEntry(:key, :value) in groups.entries)
        {
          'bucket': key,
          'sessions': value.length,
          'total_usd': pythonSum(value),
          'mean_usd': ratio(pythonSum(value), value.length),
        },
    ],
    'prefixes': [
      for (final tag in _tags)
        {
          'prefix': tag,
          'prompts': tagged[tag]?.length ?? 0,
          'sessions': {...?tagged[tag]}.length,
          'session_usd': pythonSum([
            for (final key in {...?tagged[tag]}) cost[key]!,
          ]),
        },
    ],
    'home': {
      'sessions': atHome.length,
      'usd': usdAtHome,
      'usd_share': ratio(usdAtHome, pythonSum(cost.values)),
      'session_share': ratio(atHome.length, cost.length),
    },
  };
}

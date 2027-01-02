/// What tool results and harness texts cost, each call that carries them
/// again included. Python: `tokens_api/carry.py`.
library;

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/captions.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/overview.dart';
import 'package:token_store/src/api/rows.dart';
import 'package:token_store/src/record.dart';

const int _maxFamilies = 1000;
const Set<String> _contextReads = {
  'Read:memory', 'Read:rules', 'Read:claude-md', 'Read:skill', 'Read:claude', //
};
const Set<String> _web = {'WebFetch', 'WebSearch'};

typedef _Groups = Map<String, List<Json>>;

Json _row(Object? label, Object? detail, List<Object?> numbers) {
  final [count, tokens, create, carry] = numbers;
  final (made, carried) = (create as num? ?? 0.0, carry as num? ?? 0.0);
  return {
    'label': label,
    'detail': detail,
    'count': count,
    'tokens': tokens ?? 0,
    'create_usd': made,
    'carry_usd': carried,
    'total_usd': made + carried,
  };
}

_Groups _sorted(_Groups groups) => {
  for (final MapEntry(:key, :value) in groups.entries)
    key: falling(value, const ['total_usd']),
};

_Groups _calls(Database db, Filters filters) {
  final out = <String, List<Json>>{};
  for (final found in db.select(
    'SELECT name, family, target, COUNT(*), SUM(result_tokens), SUM(images),'
    ' SUM(create_usd), SUM(carry_usd) FROM calls WHERE$kTurnsClause'
    " AND name != 'Bash' GROUP BY name, family, target",
    filters.values,
  )) {
    final [name, family as String, target, count!, tokens, images, ...usd] =
        found.values;
    final row = _row(family, target, [count, tokens, ...usd]);
    final group = family.startsWith('mcp:')
        ? 'mcp'
        : family == 'skill'
        ? 'skills'
        : _contextReads.contains(family)
        ? 'context_reads'
        : _web.contains(name)
        ? 'web'
        : null;
    if (group != null) (out[group] ??= []).add(row);
    if ((images as int? ?? 0) != 0) {
      (out['images'] ??= []).add(_row(name, target, [images, tokens, ...usd]));
    }
    if (name == 'Read' && (count as int) > 1) (out['rereads'] ??= []).add(row);
  }
  return _sorted(out);
}

_Groups _marks(Database db, Filters filters) {
  final out = <String, List<Json>>{};
  for (final found in db.select(
    'SELECT kind, name, detail, SUM(count), SUM(tokens), SUM(create_usd),'
    ' SUM(carry_usd) FROM marks WHERE$kTurnsClause'
    ' AND tokens > 0 GROUP BY kind, name, detail',
    filters.values,
  )) {
    final [kind as String, name, detail, ...numbers] = found.values;
    final isHook = kind.startsWith('hook_');
    final group = isHook
        ? 'hooks'
        : kind == 'image'
        ? 'pasted_images'
        : 'attachments';
    final label = isHook ? '$name (${kind.substring(5)})' : name;
    (out[group] ??= []).add(_row(label, detail, numbers));
  }
  return _sorted(out);
}

List<Json> _daily(Database db, Filters filters) {
  String of(String table) =>
      "SELECT day, '$table', SUM(create_usd + carry_usd) FROM $table"
      ' WHERE$kTurnsClause GROUP BY day';
  final days = <String, Map<Object?, Object?>>{};
  for (final row in db.select('${of('calls')} UNION ALL ${of('marks')}', [
    ...filters.values,
    ...filters.values,
  ])) {
    final [day as String, source, usd] = row.values;
    (days[day] ??= {})[source] = usd;
  }
  return [
    for (final one in byName(days))
      {
        'day': one.key,
        'results_usd': one.value['calls'] ?? 0.0,
        'context_usd': one.value['marks'] ?? 0.0,
      },
  ];
}

Json _family(Row found) {
  final [family, ...numbers, calls] = found.values;
  return {
    ..._row(family, '', numbers),
    'carried_calls': double.parse(
      pythonFixed((calls as num? ?? 0).toDouble(), 1),
    ),
  };
}

/// The panel.
Json carry(Database db, Filters filters) {
  final calls = _calls(db, filters);
  final marks = _marks(db, filters);
  final daily = _daily(db, filters);
  return {
    'caption': kCarry,
    'totals': {
      'carry_total_usd': amountOf([
        for (final day in daily)
          {'usd': (day['results_usd']! as num) + (day['context_usd']! as num)},
      ], 'usd'),
      'spend_usd': spentIn(db, filters),
    },
    'daily': daily,
    'families': [
      for (final row in db.select(
        'SELECT family, COUNT(*), SUM(result_tokens), SUM(create_usd),'
        ' SUM(carry_usd), AVG(carry_calls) FROM calls WHERE$kTurnsClause'
        ' GROUP BY family ORDER BY SUM(create_usd + carry_usd) DESC LIMIT ?',
        [...filters.values, _maxFamilies],
      ))
        _family(row),
    ],
    for (final name in const [
      'mcp', 'skills', 'context_reads', 'web', 'images', 'rereads', //
    ])
      name: calls[name] ?? const <Json>[],
    for (final name in const ['hooks', 'attachments', 'pasted_images'])
      name: marks[name] ?? const <Json>[],
  };
}

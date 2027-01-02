/// The text that each call carries, and what that costs on a day. Python:
/// `tokens_api/prefix.py`.
library;

import 'dart:math';

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/captions.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/overview.dart';
import 'package:token_store/src/api/rows.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

const int _bytesPerToken = 4;
const String _filteredBy =
    'date range only for sizes, prunes and snapshots (they are global);'
    ' calls/day honours date, cwd, model and scope';
const String _sizes =
    'SELECT s.path, s.ts, s.bytes, f.kind FROM context_sizes s'
    ' JOIN context_files f ON f.path = s.path'
    " WHERE f.standing = 'always' AND s.ts <= ? ORDER BY s.ts";
const String _changes =
    'SELECT h.path, h.ts, h.bytes, h.source, h.prev, f.kind FROM ('
    ' SELECT path, ts, bytes, source,'
    ' LAG(bytes) OVER (PARTITION BY path ORDER BY ts) AS prev'
    ' FROM context_sizes) h'
    ' LEFT JOIN context_files f ON f.path = h.path'
    " WHERE (h.source = 'git' OR h.source LIKE 'prune%')"
    ' AND h.ts BETWEEN ? AND ? ORDER BY h.ts DESC';

/// The tokens and the files of each kind.
typedef _Kinds = Map<String, (int, int)>;

_Kinds _byKind(Map<String, (String, int)> state) {
  final kinds = <String, (int, int)>{};
  for (final (kind, size) in state.values) {
    final (bytes, files) = kinds[kind] ?? (0, 0);
    kinds[kind] = (bytes + size, files + (size > 0 ? 1 : 0));
  }
  return {
    for (final MapEntry(:key, value: (bytes, files)) in kinds.entries)
      key: (bytes ~/ _bytesPerToken, files),
  };
}

int _total(_Kinds kinds) => kinds.values.fold(0, (sum, kind) => sum + kind.$1);

/// The kinds at the start, the kinds at the end, and the days between.
(_Kinds, _Kinds, List<Json>) _replay(Database db, Filters filters) {
  final state = <String, (String, int)>{};
  final days = <String, int>{};
  _Kinds? start;
  _Kinds begin() {
    final kinds = _byKind(state);
    if (state.isNotEmpty) days[dayOf(filters.since)] = _total(kinds);
    return kinds;
  }

  for (final row in db.select(_sizes, [filters.until])) {
    final stamp = (row['ts'] as num).toDouble();
    final inside = stamp >= filters.since;
    if (inside) start ??= begin();
    state[row['path'] as String] = (
      row['kind'] as String,
      (row['bytes'] ?? 0) as int,
    );
    if (inside) days[dayOf(stamp)] = _total(_byKind(state));
  }
  start ??= begin();
  final end = _byKind(state);
  if (state.isNotEmpty) days[dayOf(filters.until)] = _total(end);
  return (
    start,
    end,
    [
      for (final MapEntry(:key, :value) in byName<int>(days))
        {'day': key, 'tokens': value},
    ],
  );
}

List<Json> _surfaces(_Kinds start, _Kinds end, double? Function(int) costs) {
  final rows = <String, Json>{};
  for (final kind in {...start.keys, ...end.keys}) {
    final (tokens, files) = end[kind] ?? (0, 0);
    final first = start[kind]?.$1 ?? 0;
    rows[kind] = {
      'surface': kind,
      'files': files,
      'start_tokens': first,
      'tokens': tokens,
      'delta_tokens': tokens - first,
      'usd_per_day': costs(tokens),
    };
  }
  return falling([for (final row in byName(rows)) row.value], const ['tokens']);
}

List<Json> _prunes(Database db, Filters filters) => [
  for (final row in db.select(_changes, [filters.since, filters.until]))
    {
      'ts': row['ts'],
      'path': row['path'],
      'surface': textOr(row['kind'], 'not standing'),
      'source': row['source'],
      'bytes': row['bytes'],
      'delta_bytes': row['prev'] == null
          ? null
          : (row['bytes'] as int) - (row['prev'] as int),
    },
];

List<Json> _audit(Database db, Filters filters) {
  final points = <Json>[];
  for (final row in db.select(
    'SELECT name, metrics FROM snapshots WHERE until BETWEEN ? AND ?'
    ' ORDER BY until',
    [filters.since, filters.until],
  )) {
    final metrics = objectOf(pythonJsonDecode(textOr(row['metrics'], '{}')));
    final standing = metrics?['standing_tokens_est'];
    if (standing != null) points.add({'day': row['name'], 'tokens': standing});
  }
  return points;
}

/// The panel.
Json prefix(Database db, Filters filters) {
  final found = metaOf(db, 'cache_read_usd_per_mtok') ?? '';
  final price = found.isEmpty ? 0.0 : double.parse(found);
  final count =
      db
              .select(
                'SELECT COUNT(*) FROM turns WHERE$kTurnsClause',
                filters.values,
              )
              .single
              .columnAt(0)
          as int;
  final calls = count / (max(filters.until - filters.since, 1) / 86400);
  double? costs(num? tokens) =>
      tokens == null ? null : tokens * calls * price / 1e6;
  final (start, end, points) = _replay(db, filters);
  final audit = _audit(db, filters);
  final prunes = _prunes(db, filters);
  final audited = audit.lastOrNull?['tokens'] as num?;
  final files = _total(end);
  return {
    'caption': kPrefix,
    'filtered_by': _filteredBy,
    'totals': {
      'audit_tokens': audited,
      'files_tokens': files,
      'calls_per_day': calls,
      'price_per_mtok': price,
      'audit_usd_per_day': costs(audited),
      'files_usd_per_day': costs(files),
      'pruned_bytes': prunes.fold(0, (sum, row) {
        final less = (row['delta_bytes'] ?? 0) as int;
        final pruned = (row['source']! as String).startsWith('prune');
        return pruned && less < 0 ? sum - less : sum;
      }),
    },
    'series': [
      {'label': 'files', 'points': points},
      {'label': 'audit', 'points': audit},
    ],
    'surfaces': _surfaces(start, end, costs),
    'prunes': prunes,
  };
}

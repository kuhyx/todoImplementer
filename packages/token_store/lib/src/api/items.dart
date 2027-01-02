/// What each item of the board, each repository and each stage cost.
/// Python: `tokens_api/items.py`.
library;

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/api/ships.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';
import 'package:token_store/src/streams.dart';

class _Sum {
  new(this.names);

  final Json names;
  double usd = 0;
  int calls = 0;
  int sessions = 0;

  Json get json => {...names, 'sessions': sessions, 'calls': calls, 'usd': usd};
}

List<Json> _dearest(Iterable<_Sum> sums) => sortedBy(sums, (a, b) {
  final found = b.usd.compareTo(a.usd);
  if (found != 0) return found;
  for (final name in a.names.keys) {
    final order = compareByCodePoint('${a.names[name]}', '${b.names[name]}');
    if (order != 0) return order;
  }
  return 0;
}).map((sum) => sum.json).toList();

/// The costs in the dates of [filters] of the runs in the folder [board],
/// next to what a shipped part and a day by hand cost.
Json items(Database db, Filters filters, String board) {
  final known = StreamIndex(board).sessionItems();
  final byItem = <SessionItem, _Sum>{};
  final byRepo = <String, _Sum>{};
  final byStage = <String, _Sum>{};
  var total = 0.0;
  for (final row in db.select(
    'SELECT key, usd, calls FROM session_summary'
    ' WHERE first_ts BETWEEN ? AND ?'
    " AND (? = '' OR cwd = ? OR cwd LIKE ? || '/%')",
    [filters.since, filters.until, ...filters.folder],
  )) {
    final found = known[row['key']];
    if (found == null) continue;
    final (:item, :repo, :stage) = found;
    final usd = (row['usd'] as num? ?? 0).toDouble();
    for (final sum in [
      byItem[found] ??= _Sum({'item': item, 'repo': repo, 'stage': stage}),
      byRepo[repo] ??= _Sum({'repo': repo}),
      byStage[stage] ??= _Sum({'stage': stage}),
    ]) {
      sum
        ..usd += usd
        ..calls += row['calls'] as int? ?? 0
        ..sessions += 1;
    }
    total += usd;
  }
  return {
    'items': _dearest(byItem.values),
    'repos': _dearest(byRepo.values),
    'stages': _dearest(byStage.values),
    'total_usd': total,
    ...ships(db, filters, board, known.keys.toSet()),
  };
}

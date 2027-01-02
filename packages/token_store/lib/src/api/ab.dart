/// The A/B tests of subagents: judgment and build. Python:
/// `tokens_api/ab.py`, `ab_rows.py`, `ab_stats.py`.
library;

import 'package:python_compat/python_compat.dart';
import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/api/filters.dart';
import 'package:token_store/src/arms.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

const List<String> _arms = ['sonnet', 'opus'];
const String _none = '—';

const Map<String, String> _labels = {
  'redo': 'redo rate (similar Agent re-dispatched)',
  'followup': 'follow-up rate (SendMessage after return)',
  'error': 'error / aborted rate',
  'correction': 'user-correction rate (noisy: phrase match)',
};

const String _rows =
    'SELECT arm, usd, duration_s, redo, followup, error, correction, tag'
    ' FROM ab_rows WHERE'
    " (? = '' OR cwd = ? OR cwd LIKE ? || '/%')"
    " AND (? = '' OR model_group(model) = ?)"
    ' AND (? = -1 OR is_sub = ?)';

/// The judgment test as the ingest left it.
Json abPayload(Database db) =>
    metaObject(db, 'ab') ?? _collecting('judgment: n=0');

Json _collecting(String text) => {
  'arms': <String, Object?>{},
  'banner': {'level': 'grey', 'text': text},
};

/// The one line about the judgment test.
Json abBanner(Database db) =>
    objectOf(abPayload(db)['banner']) ??
    {'level': 'grey', 'text': 'judgment: n=0'};

Json _build(Database db) {
  final found = metaObject(db, 'ab_build') ?? _collecting('build: n=0');
  return {...found, 'metrics': _measures(found)};
}

String _share(Object? value) =>
    '${pythonFixed((value! as num).toDouble() * 100, 1)}%';

String _usd(Object? value) => '\$${pythonFixed((value! as num).toDouble(), 2)}';

String _duration(Object? value) {
  final seconds = (value! as num).toDouble();
  if (seconds < 60) return '${roundHalfEven(seconds)}s';
  final minutes = roundHalfEven(seconds / 60);
  return seconds < 3600
      ? '${minutes}m'
      : '${minutes ~/ 60}h${'${minutes % 60}'.padLeft(2, '0')}';
}

String _span(Json cell, String name, String Function(Object? value) text) =>
    '${text(cell[name])} [${text(cell['low'])}, ${text(cell['high'])}]';

/// The numbers of both arms as the lines of one table.
List<Json> _measures(Json payload) {
  final arms = objectOf(payload['arms']) ?? const {};
  final diffs = objectOf(payload['diffs']) ?? const {};
  Json line(
    String measure,
    String Function(Json? arm) text, [
    String difference = '',
  ]) => {
    'difference': difference,
    'measure': measure,
    for (final name in _arms) name: text(objectOf(arms[name])),
  };
  String rate(Json? cell) =>
      cell?['rate'] == null ? _none : _span(cell!, 'rate', _share);
  String of(Json? arm, String key, String Function(Json cell) text) {
    final cell = objectOf(arm?[key]);
    return cell == null ? _none : text(cell);
  }

  return [
    line('n', (arm) => '${arm?['n'] ?? 0}'),
    line(
      'cost per agent (mean, 95% CI)',
      (arm) => of(arm, 'usd', (cell) => _span(cell, 'mean', _usd)),
    ),
    line(
      'duration (mean)',
      (arm) => of(arm, 'duration_s', (cell) => _duration(cell['mean'])),
    ),
    for (final MapEntry(:key, :value) in _labels.entries)
      line(value, (arm) => rate(objectOf(arm?[key])), switch (objectOf(
        diffs[key],
      )) {
        null => _none,
        final diff => _span(diff, 'diff', _share),
      }),
    line(
      'parent session end tag',
      (arm) => of(
        arm,
        'tags',
        (tags) =>
            [for (final MapEntry(:key, :value) in tags.entries) '$key $value']
                .join(', '),
      ),
    ),
  ];
}

/// The arms and their differences, counted from the rows inside [filters].
Json _recount(Database db, Filters filters) {
  final arms = <String, List<Outcome>>{for (final name in _arms) name: []};
  for (final row in db.select(_rows, filters.rest)) {
    arms[row.columnAt(0)]?.add((
      key: '',
      ts: 0,
      usd: (row.columnAt(1) as num).toDouble(),
      duration: (row.columnAt(2) as num).toDouble(),
      isRedone: pythonTruthOf(row.columnAt(3)),
      isFollowedUp: pythonTruthOf(row.columnAt(4)),
      isError: pythonTruthOf(row.columnAt(5)),
      isCorrected: pythonTruthOf(row.columnAt(6)),
      tag: row.columnAt(7) as String,
    ));
  }
  final found = compareArms(arms['sonnet']!, arms['opus']!, 0, '');
  return {'arms': found['arms'], 'diffs': found['diffs']};
}

bool _hasRows(Database db) => db
    .select("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ab_rows'")
    .isNotEmpty;

/// The panel.
Json ab(Database db, Filters filters) {
  final isScoped =
      filters.cwd.isNotEmpty ||
      filters.model.isNotEmpty ||
      filters.scope != 'all';
  final recounts = isScoped && _hasRows(db);
  final found = {...abPayload(db), if (recounts) ..._recount(db, filters)};
  return {
    ...found,
    'metrics': _measures(found),
    'filtered_by': recounts
        ? 'all time; arms recounted for cwd/model/scope'
        : 'all time, all assignments',
    'build': _build(db),
  };
}

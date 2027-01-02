/// Searches, filters, sorts and cuts each table of an answer, and says in
/// `_tables` what its columns are. Python: `tokens_api/tables.py`.
library;

import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/api/query.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

/// The parameters that a table has when the query names none.
typedef TableDefaults = Map<String, Map<String, String>>;

const String _prefix = 't.';
const String _about = '_tables';

/// One repeated value offers no choice.
const int _fewest = 2;
const int _most = 30;

/// A longer value makes a pick list that nobody can use.
const int _longest = 40;

class _Spec {
  const new({
    this.search = '',
    this.filters = const {},
    this.sort = const [],
    this.limit = 0,
  });

  factory of(Map<String, String> params) => _Spec(
    search: (params['q'] ?? '').toLowerCase(),
    filters: {
      for (final MapEntry(:key, :value) in params.entries)
        if (key.startsWith('f.') && value.isNotEmpty) key.substring(2): value,
    },
    sort: [
      for (final key in (params['sort'] ?? '').split(','))
        if (key.replaceAll('-', '').isNotEmpty)
          (key.replaceFirst(RegExp('^-+'), ''), key.startsWith('-')),
    ],
    limit: RegExp(r'^[0-9]+$').hasMatch(params['limit'] ?? '')
        ? int.parse(params['limit']!)
        : 0,
  );

  final String search;
  final Map<String, String> filters;
  final List<(String, bool)> sort;

  /// 0 is all.
  final int limit;

  bool keeps(Json row) {
    bool has(Object? value) =>
        value is! List && value is! Map && _text(value).contains(search);
    return (search.isEmpty || row.values.any(has)) &&
        filters.entries.every((one) => _matches(row[one.key], one.value));
  }

  List<Json> order(List<Json> rows) {
    var out = rows;
    for (final (column, isDown) in sort.reversed) {
      int compare(Json a, Json b) => isDown
          ? _compare(b[column], a[column])
          : _compare(a[column], b[column]);
      out = [
        ...sortedBy(out.where((row) => row[column] != null), compare),
        ...out.where((row) => row[column] == null),
      ];
    }
    return out;
  }
}

Map<String, _Spec> _specs(String query, TableDefaults defaults) {
  final raw = {
    for (final MapEntry(:key, :value) in defaults.entries) key: {...value},
  };
  for (final MapEntry(:key, :value) in parseQuery(
    query,
    keepsBlank: true,
  ).entries) {
    if (!key.startsWith(_prefix)) continue;
    final name = key.substring(_prefix.length);
    final end = const ['.q', '.sort', '.limit'].where(key.endsWith).firstOrNull;
    final column = name.indexOf('.f.');
    if (end != null) {
      final stop = name.length - end.length;
      final table = stop < 0 ? '' : name.substring(0, stop);
      (raw[table] ??= {})[end.substring(1)] = value.last;
    } else if (column >= 0) {
      final field = name.substring(column + 1);
      (raw[name.substring(0, column)] ??= {})[field] = value.last;
    }
  }
  return {
    for (final MapEntry(:key, :value) in raw.entries) key: _Spec.of(value),
  };
}

String _text(Object? value) => switch (value) {
  null => '',
  final String text => text.toLowerCase(),
  _ => pythonJsonEncode(value).toLowerCase(),
};

bool _matches(Object? value, String rule) {
  if (rule.startsWith('~')) {
    return _text(value).contains(rule.substring(1).toLowerCase());
  }
  if (rule.startsWith('=')) {
    return rule.substring(1).toLowerCase().split('|').contains(_text(value));
  }
  if (value is! num) return false;
  final dots = rule.indexOf('..');
  final low = pythonFloatOf(dots < 0 ? rule : rule.substring(0, dots));
  final high = pythonFloatOf(dots < 0 ? '' : rule.substring(dots + 2));
  return (low == null || value >= low) && (high == null || value <= high);
}

/// Numbers come before texts; a truth value counts as a number.
int _compare(Object? a, Object? b) {
  num? number(Object? value) => switch (value) {
    final num one => one,
    true => 1,
    false => 0,
    _ => null,
  };
  final (first, second) = (number(a), number(b));
  if (first != null && second != null) return first.compareTo(second);
  if (first != null || second != null) return first != null ? -1 : 1;
  return compareByCodePoint(_text(a), _text(b));
}

Json _kind(Iterable<Object?> values) {
  final present = values.nonNulls.toList();
  if (present.isNotEmpty && present.every((value) => value is num)) {
    return {'kind': 'number'};
  }
  if (present.any((value) => value is List || value is Map)) {
    return {'kind': 'object'};
  }
  final distinct = {
    for (final value in present) value is String ? value : _text(value),
  }.toList()..sort(compareByCodePoint);
  final isList =
      distinct.every((value) => lengthOf(value) <= _longest) &&
      distinct.length >= _fewest &&
      distinct.length <= _most &&
      distinct.length < present.length;
  return {'kind': isList ? 'enum' : 'text', if (isList) 'values': distinct};
}

class _Note {
  int total = 0;
  int matched = 0;
  int shown = 0;
  final Json columns = {};

  Json get json => {
    'total': total,
    'matched': matched,
    'shown': shown,
    'columns': columns,
  };
}

Json _walk(
  Json node,
  Map<String, _Spec> specs,
  String prefix,
  Map<String, _Note> notes,
) {
  Object? part(String key, Object? value) {
    final name = '$prefix$key';
    if (value is List && value.every((one) => one is Json)) {
      final rows = value.cast<Json>();
      final spec = specs[name] ?? const _Spec();
      final kept = rows.where(spec.keeps).toList();
      final order = spec.order(kept);
      final shown = spec.limit == 0 ? order : order.take(spec.limit).toList();
      (notes[name] ??= _Note())
        ..total += rows.length
        ..matched += kept.length
        ..shown += shown.length
        ..columns.addAll({
          for (final column in {for (final row in rows) ...row.keys})
            column: _kind(rows.map((row) => row[column])),
        });
      return [for (final row in shown) _walk(row, specs, '$name.', notes)];
    }
    return value is Json && key != _about
        ? _walk(value, specs, '$name.', notes)
        : value;
  }

  return {
    for (final MapEntry(:key, :value) in node.entries) key: part(key, value),
  };
}

/// The [payload] with its tables as the [query] wants them.
Json applyTables(
  Json payload,
  String query, [
  TableDefaults defaults = const {},
]) {
  final notes = <String, _Note>{};
  final out = _walk(payload, _specs(query, defaults), '', notes);
  out[_about] = {
    for (final MapEntry(:key, :value) in notes.entries) key: value.json,
  };
  return out;
}

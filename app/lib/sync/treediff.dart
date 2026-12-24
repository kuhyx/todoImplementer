/// Applies the worker's patches between two JSON values
/// (`server/todoimpl/relay/treediff.py` makes them and describes the
/// format; both sides test `contracts/treediff-cases.json`).
library;

import 'package:todo_implementer/model/json.dart';

/// [old] changed by [patch]. What did not change is shared with [old], never
/// copied. Throws a [FormatException] when the patch does not fit.
Object? applyDiff(Object? old, Object? patch) {
  switch (patch) {
    case null:
      return old;
    case [0, final value]:
      return value;
    case [1, final Json changed, final List<dynamic> removed] when old is Json:
      return <String, dynamic>{
        for (final MapEntry(:key, :value) in old.entries)
          if (!removed.contains(key)) key: value,
        for (final MapEntry(:key, :value) in changed.entries)
          key: applyDiff(old[key], value),
      };
    case [2, final List<dynamic> ops] when old is List:
      return _list(old, ops);
    default:
      throw const FormatException('the patch does not fit');
  }
}

List<dynamic> _list(List<dynamic> old, List<dynamic> ops) {
  final out = <dynamic>[];
  for (final op in ops) {
    switch (op) {
      case [final value]:
        out.add(value);
      case [final int from, final int count]
          when from >= 0 && count >= 0 && from + count <= old.length:
        out.addAll(old.getRange(from, from + count));
      case [final int at, final List<dynamic> patch]
          when at >= 0 && at < old.length:
        out.add(applyDiff(old[at], patch));
      default:
        throw const FormatException('the patch does not fit');
    }
  }
  return out;
}

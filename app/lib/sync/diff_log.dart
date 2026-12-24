/// What changed between two versions of a published node, applied here as
/// the PC does in `server/todoimpl/relay/difflog.py` (the operations are
/// listed there); both are held to `contracts/relay-diffs.json`.
library;

import 'dart:convert';

import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/gunzip.dart';

/// The value [op] makes from [old], which stays as it is.
Object? applyOp(Json op, Object? old) {
  if (op.containsKey('v')) return op['v'];
  if (op['o'] case final Json change) {
    final gone = change['r'] as List? ?? const [];
    final inner = change['d'] as Json? ?? const {};
    return <String, dynamic>{
      for (final MapEntry(:key, :value) in (old! as Json).entries)
        if (!gone.contains(key))
          key: switch (inner[key]) {
            final Json step => applyOp(step, value),
            _ => value,
          },
      ...?change['s'] as Json?,
    };
  }
  final items = old! as List;
  if (op['x'] case [final int start, final int gone, final List<dynamic> put]) {
    return <dynamic>[...items.take(start), ...put, ...items.skip(start + gone)];
  }
  final change = op['l'] as Json;
  final out = <dynamic>[];
  for (final piece
      in change['k'] as List? ??
          [
            [0, items.length],
          ]) {
    switch (piece) {
      case [final int from, final int n]:
        out.addAll(items.getRange(from, from + n));
      case {'+': final Object? item}:
        out.add(item);
    }
  }
  (change['d'] as Json? ?? const {}).forEach((index, step) {
    final at = int.parse(index);
    out[at] = applyOp(step as Json, out[at]);
  });
  return out;
}

/// What the PC packed into [node]: JSON text (`j`) or the same zipped (`z`).
Object? unpack(Json node) => jsonDecode(
  node['z'] is String
      ? utf8.decode(gunzip(base64Decode(node['z'] as String)))
      : node['j'] as String,
);

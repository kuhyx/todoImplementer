/// What changed between two JSON values, small enough to send in place of the
/// new one. A patch is itself JSON, one of:
///
/// - `[0, value]`: the new value;
/// - `[1, {key: patch}, [removed keys]]`: an object, other keys stay;
/// - `[2, [op, ...]]`: a list, built op by op: `[i, n]` takes n items of the
///   old list from i on, `[i, patch]` takes the old item i changed by a patch,
///   `[value]` is a new item.
///
/// `app/lib/sync/treediff.dart` applies them; `contracts/treediff-cases.json`
/// holds for both.
library;

/// A JSON object.
typedef Json = Map<String, Object?>;

const _ids = ['id', 'card', 'key', 'name']; // What names a row, in this order.

/// The patch that turns [old] into [now]; null when they are the same.
List<Object?>? diff(Object? old, Object? now) {
  if (isSame(old, now)) return null;
  if (old is Json && now is Json) {
    final order = [
      ...old.keys.where(now.containsKey),
      ...now.keys.where((key) => !old.containsKey(key)),
    ];
    // A patch cannot move a key.
    if (!isSame(order, now.keys.toList())) return [0, now];
    final changed = <String, Object?>{};
    for (final MapEntry(:key, :value) in now.entries) {
      final patch = old.containsKey(key) ? diff(old[key], value) : [0, value];
      if (patch != null) changed[key] = patch;
    }
    final gone = old.keys.where((key) => !now.containsKey(key)).toList();
    return [1, changed, gone];
  }
  if (old is List && now is List && old.isNotEmpty && now.isNotEmpty) {
    return [2, _ops(old, now)];
  }
  return [0, now];
}

/// [old] changed by [patch]; what did not change is shared with [old]. Throws
/// a [FormatException] when the patch does not fit.
Object? apply(Object? old, Object? patch) {
  switch (patch) {
    case null:
      return old;
    case [0, final value]:
      return value;
    case [1, final Json changed, final List<Object?> gone] when old is Json:
      return <String, Object?>{
        for (final MapEntry(:key, :value) in old.entries)
          if (!gone.contains(key)) key: value,
        for (final MapEntry(:key, :value) in changed.entries)
          key: apply(old[key], value),
      };
    case [2, final List<Object?> ops] when old is List:
      return [for (final op in ops) ..._taken(old, op)];
    default:
      throw const FormatException('the patch does not fit');
  }
}

Iterable<Object?> _taken(List<Object?> old, Object? op) => switch (op) {
  [final value] => [value],
  [final int from, final int count]
      when from >= 0 && count >= 0 && from + count <= old.length =>
    old.getRange(from, from + count),
  [final int at, final List<Object?> patch] when at >= 0 && at < old.length => [
    apply(old[at], patch),
  ],
  _ => throw const FormatException('the patch does not fit'),
};

/// Whether two JSON values are written the same: 1 is not 1.0, and the order of
/// the keys counts.
bool isSame(Object? a, Object? b) {
  if (identical(a, b)) return true;
  if (a is Json && b is Json) {
    if (a.length != b.length) return false;
    final others = b.entries.iterator;
    for (final MapEntry(:key, :value) in a.entries) {
      others.moveNext();
      final other = others.current;
      if (key != other.key || !isSame(value, other.value)) return false;
    }
    return true;
  }
  if (a is List && b is List) {
    if (a.length != b.length) return false;
    for (var i = 0; i < a.length; i++) {
      if (!isSame(a[i], b[i])) return false;
    }
    return true;
  }
  return a is int == b is int && a == b;
}

/// What an item is found again by: a row's id, or a plain value itself.
Object? _idOf(Object? item) {
  if (item is Json) {
    for (final key in _ids) {
      if (item[key] case final Object id when id is String || id is int) {
        return (key, id);
      }
    }
    return null;
  }
  return item == null || item is List ? null : (item is int, item);
}

List<Object?> _ops(List<Object?> old, List<Object?> now) {
  final where = <Object, int>{};
  for (final (at, item) in old.indexed) {
    if (_idOf(item) case final Object name) where.putIfAbsent(name, () => at);
  }
  final ops = <List<Object?>>[];
  for (final (at, item) in now.indexed) {
    final name = _idOf(item);
    // A row with no name is compared to the one at its own place.
    final from = name == null ? (at < old.length ? at : null) : where[name];
    if (from == null) {
      ops.add([item]);
      continue;
    }
    final patch = diff(old[from], item);
    if (patch != null) {
      ops.add(patch.first == 0 ? [item] : [from, patch]);
    } else if (ops.lastOrNull case [final int start, final int count]
        when start + count == from) {
      ops.last[1] = count + 1;
    } else {
      ops.add([from, 1]);
    }
  }
  return ops;
}

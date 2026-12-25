/// The on-device copy of what the app pulled from the PC (T2603): the last
/// board and the card details, so the app reads them offline and after a
/// restart (offline-first, `~/.claude/rules/offline-first.instructions.md`).
/// Details share a byte [PrefsLocalCopy.budget]: the web build's
/// localStorage holds about 5 MB, so the oldest saved details go first.
///
/// Every write to Android's preferences rewrites their whole file, MBs of
/// it, so copies wait for [PrefsLocalCopy.flush] (kuhy, 2026-12-24:
/// battery); only the unsent writes go to disk at once.
library;

import 'dart:convert';

import 'package:shared_preferences/shared_preferences.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/pack_codec.dart';

/// Characters of detail JSON kept on disk across all cards.
const kDetailBudget = 2000000;

/// The least time between two writes of the copies while the app is in
/// front; leaving it writes them too, so only a crash loses the last ones,
/// and those are read from the PC again.
const kKeepGap = Duration(minutes: 5);

/// One of the worker's nodes: its `value` at counter `rev`, and the `id` the
/// worker gave that value (empty: unknown, a copy from an older app).
typedef Snap = ({int rev, String id, Json value});

/// Where pulled data is kept.
abstract interface class LocalCopy {
  /// The last board, or null when none was kept.
  Json? board();

  /// The last kept value of node [name] (board, sessions, usage, merges).
  Snap? snap(String name);

  /// Keeps [snap] as node [name]'s last value.
  Future<void> saveSnap(String name, Snap snap);

  /// The last `task_detail` data of [card], or null.
  Json? detail(String card);

  /// The card's `updated` stamp when its detail was kept, also when it was let
  /// go since for room (-1: it had no stamp), or null.
  int? stamp(String card);

  /// Keeps [data] as [card]'s detail, taken at [stamp].
  Future<void> saveDetail(String card, Json data, {int? stamp});

  /// The unsent writes, oldest first (`{kind, body}` each).
  List<Json> outbox();

  /// Keeps [items] as the unsent writes.
  Future<void> saveOutbox(List<Json> items);

  /// The value of node [name], or a named answer of the usage page.
  Json? snapshot(String name);

  /// Keeps [node] as the named answer.
  Future<void> saveSnapshot(String name, Json node);
}

/// [LocalCopy] in the app's preferences.
class PrefsLocalCopy implements LocalCopy {
  /// Creates the copy.
  new(
    this.prefs, {
    this.budget = kDetailBudget,
    this.gap = Duration.zero,
    this.mirror,
    DateTime Function()? clock,
  }) : _clock = clock ?? DateTime.now,
       _wrote = (clock ?? DateTime.now)();

  /// The app's preferences.
  final SharedPreferences prefs;

  /// Characters of detail JSON kept at most.
  final int budget;

  /// The least time between two writes to disk; [flush] does not wait.
  final Duration gap;

  /// Gets every saved outbox too (the uninstall backup, ac034412-0).
  final Future<void> Function(List<Json> items)? mirror;

  final DateTime Function() _clock;
  DateTime _wrote;

  /// What is not on disk yet, by key: a [Snap], a text, or null (removed).
  final _unsaved = <String, Object?>{};

  /// Card id -> `[stamp, size, savedSeq]`, oldest evicted first. An evicted
  /// one keeps its row, size 0: it is not read again before it changes.
  late final Map<String, List<int>> _index = {
    for (final MapEntry(:key, :value)
        in (_decode(prefs.getString(_indexKey)) ?? const <String, dynamic>{})
            .entries)
      if (value is List && value.length == 3 && value.every((v) => v is int))
        key: value.cast<int>(),
  };

  static const _indexKey = 'local.details';

  static const _outboxKey = 'local.outbox';

  static String _key(String card) => 'local.detail.$card';

  static String _snapKey(String name) => 'local.kept.$name';

  static String _snapshotKey(String name) => 'local.snap.$name';

  /// Where an app from before 2026-12-24 kept node [name], as plain JSON.
  static String _oldKey(String name) =>
      name == 'board' ? 'local.board' : _snapshotKey(name);

  static Json? _decode(String? raw) {
    if (raw == null) return null;
    try {
      final node = jsonDecode(raw);
      return node is Json ? node : null;
    } on FormatException {
      return null;
    }
  }

  Json? _read(String key) => _decode(
    _unsaved.containsKey(key) ? _unsaved[key] as String? : prefs.getString(key),
  );

  bool _has(String key) => _unsaved.containsKey(key)
      ? _unsaved[key] != null
      : prefs.containsKey(key);

  Future<void> _write(Map<String, Object?> values) async {
    // Last in, last on disk: the index never names a detail still to come.
    values.keys.forEach(_unsaved.remove);
    _unsaved.addAll(values);
    if (_clock().difference(_wrote) >= gap) await flush();
  }

  /// Writes to disk what waits for it: at least every [gap] while copies
  /// come in, and when the app leaves the screen.
  Future<void> flush() {
    // One at a time: a slow older one must not write over a newer value.
    final done = _flushing.then((_) => _flush());
    _flushing = done.catchError((Object _) {});
    return done;
  }

  Future<void> _flushing = Future.value();

  Future<void> _flush() async {
    _wrote = _clock();
    for (final MapEntry(:key, :value) in {..._unsaved}.entries) {
      if (value case (:final int rev, :final String id, value: final Json v)) {
        final kept = await keptText(v, big: key == _snapKey('sessions'));
        await prefs.setString(key, '$rev $id $kept');
      } else if (value is String) {
        await prefs.setString(key, value);
      } else if (prefs.containsKey(key)) {
        await prefs.remove(key);
      }
      // One that came in meanwhile waits for the next flush.
      if (_same(_unsaved[key], value)) _unsaved.remove(key);
    }
  }

  // Two records are never known to be identical, their values are.
  static bool _same(Object? a, Object? b) =>
      a is Snap && b is Snap ? identical(a.value, b.value) : identical(a, b);

  @override
  Json? board() => snapshot('board');

  @override
  List<Json> outbox() =>
      objs(_decode(prefs.getString(_outboxKey)) ?? const {}, 'items');

  @override
  Future<void> saveOutbox(List<Json> items) async {
    await prefs.setString(_outboxKey, jsonEncode({'items': items}));
    await mirror?.call(items);
  }

  @override
  Json? detail(String card) =>
      _index.containsKey(card) ? _read(_key(card)) : null;

  @override
  int? stamp(String card) {
    final row = _index[card];
    if (row == null) return null;
    if (row[1] == 0) return row[0];
    // Without its text (a crash between two writes) it is read again.
    return row[0] < 0 || !_has(_key(card)) ? null : row[0];
  }

  @override
  Future<void> saveDetail(String card, Json data, {int? stamp}) async {
    final raw = jsonEncode(data);
    if (raw.length > budget) return;
    _index.remove(card);
    final seq = _index.values.fold(0, (m, r) => r[2] > m ? r[2] : m) + 1;
    var used = _index.values.fold(0, (s, r) => s + r[1]) + raw.length;
    final oldest = _index.keys.toList()
      ..sort((a, b) => _index[a]![2].compareTo(_index[b]![2]));
    final gone = <String>[];
    for (final card in oldest) {
      if (used <= budget) break;
      final [at, size, saved] = _index[card]!;
      if (size == 0) continue;
      used -= size;
      _index[card] = [at, 0, saved];
      gone.add(card);
    }
    _index[card] = [stamp ?? -1, raw.length, seq];
    await _write({
      for (final card in gone) _key(card): null,
      _key(card): raw,
      _indexKey: jsonEncode(_index),
    });
  }

  @override
  Snap? snap(String name) {
    if (_unsaved[_snapKey(name)] case final Snap snap) return snap;
    try {
      final raw = prefs.getString(_snapKey(name));
      if (raw != null) {
        final rev = raw.indexOf(' ');
        final id = raw.indexOf(' ', rev + 1);
        final value = keptValue(raw.substring(id + 1));
        if (value is Json) {
          return (
            rev: int.parse(raw.substring(0, rev)),
            id: raw.substring(rev + 1, id),
            value: value,
          );
        }
      }
    } on FormatException {
      // Damaged: read from the PC again.
    }
    final old = _decode(prefs.getString(_oldKey(name)));
    return old == null ? null : (rev: 0, id: '', value: old);
  }

  @override
  Future<void> saveSnap(String name, Snap snap) =>
      _write({_snapKey(name): snap, _oldKey(name): null});

  @override
  Json? snapshot(String name) => snap(name)?.value ?? _read(_snapshotKey(name));

  @override
  Future<void> saveSnapshot(String name, Json node) =>
      _write({_snapshotKey(name): jsonEncode(node)});
}

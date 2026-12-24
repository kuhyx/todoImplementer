/// The on-device copy of what the app pulled from the PC (T2603): the last
/// board and the card details, so the app reads them offline and after a
/// restart (offline-first, `~/.claude/rules/offline-first.instructions.md`).
/// Details share a byte [PrefsLocalCopy.budget]: the web build's
/// localStorage holds about 5 MB, so the oldest saved details go first.
library;

import 'dart:convert';

import 'package:shared_preferences/shared_preferences.dart';
import 'package:todo_implementer/model/json.dart';

/// Characters of detail JSON kept on disk across all cards.
const kDetailBudget = 2000000;

/// The least time between two disk writes of one big value. Android's
/// preferences are one file (5 MB here) that every write writes whole; the
/// board alone moved it once a second.
const kDiskGap = Duration(seconds: 30);

/// Where pulled data is kept.
abstract interface class LocalCopy {
  /// The last `snap/board` node, or null when none was kept.
  Json? board();

  /// Keeps [node] as the last board.
  Future<void> saveBoard(Json node);

  /// The last `task_detail` data of [card], or null.
  Json? detail(String card);

  /// The card's `updated` stamp when its detail was kept, or null.
  int? stamp(String card);

  /// Keeps [data] as [card]'s detail, taken at [stamp].
  Future<void> saveDetail(String card, Json data, {int? stamp});

  /// The unsent writes, oldest first (`{kind, body}` each).
  List<Json> outbox();

  /// Keeps [items] as the unsent writes.
  Future<void> saveOutbox(List<Json> items);

  /// A named snapshot (e.g., 'sessions', 'usage'), or null.
  Json? snapshot(String name);

  /// Keeps [node] as the named snapshot.
  Future<void> saveSnapshot(String name, Json node);

  /// Writes what still waits for its turn on the disk (the app is hidden
  /// and may be killed).
  Future<void> flush();
}

/// [LocalCopy] in the app's preferences.
class PrefsLocalCopy implements LocalCopy {
  /// Creates the copy.
  new(
    this.prefs, {
    this.budget = kDetailBudget,
    this.mirror,
    DateTime Function()? clock,
  }) : _clock = clock ?? DateTime.now;

  /// The app's preferences.
  final SharedPreferences prefs;

  /// Characters of detail JSON kept at most.
  final int budget;

  /// Gets every saved outbox too (the uninstall backup, ac034412-0).
  final Future<void> Function(List<Json> items)? mirror;

  final DateTime Function() _clock;

  /// Values newer than their copy on the disk.
  final _held = <String, Json>{};

  /// When each held key was last written.
  final _wroteAt = <String, DateTime>{};

  /// Keeps [node] under [key]: on the disk now, or in [_held] until
  /// [kDiskGap] is over or the app is hidden.
  Future<void> _put(String key, Json node) async {
    final now = _clock();
    final last = _wroteAt[key];
    _held[key] = node;
    if (last != null && now.difference(last) < kDiskGap) return;
    await _write(key, now);
  }

  Future<void> _write(String key, DateTime now) async {
    final node = _held[key];
    if (node == null) return;
    _wroteAt[key] = now;
    await prefs.setString(key, jsonEncode(node));
    if (identical(_held[key], node)) _held.remove(key);
  }

  @override
  Future<void> flush() async {
    await _saving;
    final now = _clock();
    for (final key in _held.keys.toList()) {
      await _write(key, now);
    }
  }

  Json? _get(String key) => _held[key] ?? _decode(prefs.getString(key));

  static const _boardKey = 'local.board';

  /// Card id -> `[stamp, size, savedSeq]`, oldest evicted first.
  static const _indexKey = 'local.details';

  static const _outboxKey = 'local.outbox';

  static String _key(String card) => 'local.detail.$card';

  Json? _decode(String? raw) {
    if (raw == null) return null;
    try {
      final node = jsonDecode(raw);
      return node is Json ? node : null;
    } on FormatException {
      return null;
    }
  }

  /// Read once: every board asks for the stamp of each of its cards.
  late final Map<String, List<int>> _index = {
    for (final MapEntry(:key, :value)
        in (_decode(prefs.getString(_indexKey)) ?? const <String, dynamic>{})
            .entries)
      if (value is List && value.length == 3 && value.every((v) => v is int))
        key: value.cast<int>(),
  };

  @override
  Json? board() => _get(_boardKey);

  @override
  List<Json> outbox() =>
      objs(_decode(prefs.getString(_outboxKey)) ?? const {}, 'items');

  @override
  Future<void> saveOutbox(List<Json> items) async {
    await prefs.setString(_outboxKey, jsonEncode({'items': items}));
    await mirror?.call(items);
  }

  @override
  Future<void> saveBoard(Json node) => _put(_boardKey, node);

  @override
  Json? detail(String card) =>
      _index.containsKey(card) ? _decode(prefs.getString(_key(card))) : null;

  @override
  int? stamp(String card) {
    final row = _index[card];
    return row == null || row[0] < 0 ? null : row[0];
  }

  /// The save under way: details arrive side by side and share the index.
  Future<void> _saving = Future.value();

  @override
  Future<void> saveDetail(String card, Json data, {int? stamp}) {
    final save = _saving.then((_) => _saveDetail(card, data, stamp));
    _saving = save.catchError((_) {});
    return save;
  }

  Future<void> _saveDetail(String card, Json data, int? stamp) async {
    final raw = jsonEncode(data);
    if (raw.length > budget) return;
    final index = _index..remove(card);
    final seq = index.values.fold(0, (m, r) => r[2] > m ? r[2] : m) + 1;
    var used = index.values.fold(0, (s, r) => s + r[1]) + raw.length;
    final oldest = index.keys.toList()
      ..sort((a, b) => index[a]![2].compareTo(index[b]![2]));
    var evicted = false;
    for (final gone in oldest) {
      if (used <= budget) break;
      used -= index.remove(gone)![1];
      await prefs.remove(_key(gone));
      evicted = true;
    }
    // Most details come back as they were: only the stamp moved.
    if (prefs.getString(_key(card)) != raw) {
      await prefs.setString(_key(card), raw);
    }
    index[card] = [stamp ?? -1, raw.length, seq];
    await _put(_indexKey, {...index});
    // An index that still names a removed detail would never fetch it again.
    if (evicted) await _write(_indexKey, _clock());
  }

  static String _snapshotKey(String name) => 'local.snap.$name';

  @override
  Json? snapshot(String name) => _get(_snapshotKey(name));

  @override
  Future<void> saveSnapshot(String name, Json node) =>
      _put(_snapshotKey(name), node);
}

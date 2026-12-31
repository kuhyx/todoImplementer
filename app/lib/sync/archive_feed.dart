/// Every note of the todo store, kept on the device and brought up to date by
/// what changed (`server/todoimpl/service/archive.py`).
library;

import 'package:flutter/foundation.dart';
import 'package:todo_implementer/model/archive.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/archive_store.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/pack_codec.dart';

/// How far before the newest change a sync starts: the other PC's changes
/// reach the store late, with the stamp of when they were made.
const kLate = Duration(days: 1);

/// The notes behind the Notes page.
class ArchiveFeed {
  /// Reads through [relay] and keeps the notes in [store].
  new({required this.relay, required this.store});

  /// The link to the PC.
  final BoardRelay relay;

  /// The kept copy.
  final ArchiveStore store;

  final _notes = ValueNotifier<List<ArchiveNote>?>(null);
  final _held = <String, ArchiveNote>{};
  String _stamp = '';
  bool _moved = false; // something is held that is not shown or kept yet
  Future<RelayFailed?>? _running;

  /// The notes, the last changed first; null before the first are here.
  ValueListenable<List<ArchiveNote>?> get notes => _notes;

  /// The note [id] as it is now, or null.
  ArchiveNote? find(String id) => _held[id];

  /// Shows the kept copy, then what changed since. The answer is why the PC
  /// could not be read, null when it was. One sync runs at a time.
  Future<RelayFailed?> sync() =>
      _running ??= _sync().whenComplete(() => _running = null);

  Future<RelayFailed?> _sync() async {
    if (_notes.value == null) {
      if (await store.load() case final kept?) {
        for (final row in objs(kept, 'notes')) {
          _held[str(row, 'id')] = ArchiveNote(row);
        }
        _stamp = str(kept, 'stamp');
        _show();
      }
    }
    var from = _early(_stamp);
    while (true) {
      final out = await relay.send('notes', {'since': from});
      if (out is RelayFailed) return out;
      final page = (out as RelayOk).data;
      final value = await unpacked(str(page, 'z'));
      if (value is Json) _take(value);
      final stamp = str(page, 'stamp');
      final more = (intOr(page, 'left') ?? 0) > 0 && stamp.compareTo(from) > 0;
      if (stamp.compareTo(_stamp) > 0) _stamp = stamp;
      from = stamp;
      if (!more) break;
    }
    if (_moved || _notes.value == null) {
      _show();
      await _save();
    }
    return null;
  }

  /// Takes over [page].
  void _take(Json page) {
    for (final row in objs(page, 'notes')) {
      if (mapEquals(_held[str(row, 'id')]?.raw, row)) continue;
      _held[str(row, 'id')] = ArchiveNote(row);
      _moved = true;
    }
    for (final id in strs(page, 'gone')) {
      _moved = _held.remove(id) != null || _moved;
    }
  }

  void _show() => _notes.value = _held.values.toList()
    ..sort((a, b) => str(b.raw, 'updated').compareTo(str(a.raw, 'updated')));

  Future<void> _save() {
    _moved = false;
    return store.save({
      'stamp': _stamp,
      'notes': [for (final n in _held.values) n.raw],
    });
  }

  /// Gives note [id] another [status] or [priority]; null when the PC took
  /// it, or when it waits for the network.
  Future<RelayFailed?> change(
    String id, {
    String? status,
    String? priority,
  }) async {
    final out = await relay.send('note_set', {
      'args': {'id': id, 'status': ?status, 'priority': ?priority},
    });
    if (out is RelayFailed) return out;
    if (_held[id] case final note?) {
      // Queued for the network, the answer names no note: his pick stands.
      final now = objOr((out as RelayOk).data, 'note');
      _held[id] = note.changed(
        now ?? {'status': ?status, 'priority': ?priority},
      );
      _show();
      await _save();
    }
    return null;
  }

  static String _early(String stamp) {
    final at = DateTime.tryParse(stamp.split('Z').first);
    return at == null ? '' : '${at.subtract(kLate).toIso8601String()}Z';
  }
}

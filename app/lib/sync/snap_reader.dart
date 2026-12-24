/// The phone's copy of the worker's nodes (board, sessions, usage, merges),
/// kept up to date by what changed (kuhy, 2026-12-24: battery). The
/// sessions list is 2.7 MB and moves every 9 s: read whole each time it was
/// 1.4 GB an hour; a delta is under 1 KB.
///
/// `pack/<name>` is a whole value, `delta/<name>/r<rev>` turns the value
/// before `rev` into the one at it (`server/todoimpl/relay/packs.py`,
/// DOCS-native-app-relay-publish.md). A delta names the value it
/// starts from: one that does not fit the copy is never applied, the pack is
/// read again instead.
library;

import 'package:rtdb_relay/rtdb_relay.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/layout.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/local_copy.dart';
import 'package:todo_implementer/sync/pack_codec.dart';
import 'package:todo_implementer/sync/treediff.dart';

/// A delta's key under `delta/<name>` (`packs.key` on the PC).
String deltaKey(int rev) => 'r${'$rev'.padLeft(9, '0')}';

/// Reads the nodes through [client] and keeps them in `local`.
class SnapReader {
  /// Creates the reader; the kept copies in [local] are its first values.
  new(this.client, {this.local});

  /// The sealed REST client.
  final RtdbClient client;

  /// The on-device copy: this reader alone writes the nodes there.
  final LocalCopy? local;

  static const Snap _none = (rev: 0, id: '', value: {});

  final _held = <String, Snap>{};
  final _busy = <String, Future<void>>{};

  Snap _of(String name) => _held[name] ??= local?.snap(name) ?? _none;

  /// Node [name] as this reader last had it, or null.
  Json? kept(String name) {
    final snap = _of(name);
    return identical(snap.value, _none.value) ? null : snap.value;
  }

  /// Node [name] as it is now; null when the PC never wrote it. [known] is
  /// the rev the watcher reported: with it, a node one step ahead costs one
  /// small read. The same object comes back while nothing changed.
  Future<Json?> read(String name, {int? known}) {
    // One read of a node at a time: the second starts from the first's.
    final read = (_busy[name] ?? Future.value()).then((_) async {
      final track = LoadSteps.current?.track(Steps.phoneRead);
      if (track == null) return (await _read(name, known))?.value;
      try {
        return (await track.run(() => _read(name, known)))?.value;
      } finally {
        track.done();
      }
    });
    _busy[name] = read.then((_) {}, onError: (Object _) {});
    return read;
  }

  Future<Snap?> _read(String name, int? known) async {
    final held = _of(name);
    if (known != null && held.id.isNotEmpty) {
      if (known == held.rev) return held;
      if (known == held.rev + 1) {
        final delta = await client.get(
          fullPath('delta/$name/${deltaKey(known)}'),
        );
        final next = await _after(held, {deltaKey(known): delta});
        if (next.rev == known) return _keep(name, next);
      }
    }
    final rev = await client.get(fullPath('rev'));
    final now = revOf(rev, name);
    if (held.id.isNotEmpty) {
      if (now == held.rev) return held;
      final from = revOf(rev is Json ? rev['from'] : null, name);
      if (now > held.rev && from > 0 && from <= held.rev + 1) {
        final next = await _after(held, await _deltas(name, held.rev + 1));
        if (next.rev >= now) return _keep(name, next);
      }
    }
    final pack = await client.get(fullPath('pack/$name'));
    if (pack is! Json) return null;
    final value = await unpacked(str(pack, 'z'));
    if (value is! Json) return null;
    var next = (rev: revOf(pack, 'rev'), id: str(pack, 'id'), value: value);
    if (next.rev < now) {
      next = await _after(next, await _deltas(name, next.rev + 1));
    }
    return _keep(name, next);
  }

  Future<Object?> _deltas(String name, int from) =>
      client.get(fullPath('delta/$name'), query: keyRangeQuery(deltaKey(from)));

  /// [snap] with each of the [deltas] that follow it applied, as far as they
  /// go without a gap and fit.
  static Future<Snap> _after(Snap snap, Object? deltas) async {
    var at = snap;
    if (deltas is! Json) return at;
    while (true) {
      final delta = deltas[deltaKey(at.rev + 1)];
      if (delta is! Json || str(delta, 'was') != at.id) return at;
      try {
        final value = applyDiff(at.value, await unpacked(str(delta, 'z')));
        if (value is! Json) return at;
        at = (rev: at.rev + 1, id: str(delta, 'id'), value: value);
      } on Object {
        // Damaged: the browser's inflate throws no FormatException.
        return at;
      }
    }
  }

  Snap _keep(String name, Snap snap) {
    _held[name] = snap;
    // A full disk costs the copy, never the live answer.
    local?.saveSnap(name, snap).ignore();
    return snap;
  }
}

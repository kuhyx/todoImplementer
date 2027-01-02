/// What a phone reads of a node: `pack/<name>`, the whole value, and
/// `delta/<name>/r<rev>`, the changes of one rev.
///
/// A phone that holds rev N reads the deltas after N: a few KB in place of
/// 2.6 MB. Each value has a random `id`, and a delta names the one it starts
/// from (`was`): two PCs that write the same rev never leave a phone with a
/// mix. See `DOCS-native-app-relay-publish.md`.
library;

import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:phone_relay/src/tree_diff.dart';
import 'package:rtdb_relay_dart/rtdb_relay_pc.dart';

/// A new pack comes when the deltas after the last one are over this share.
const double kShare = 0.5;

/// A pack counts as this big at least: the deltas of a small node are never
/// small beside it.
const int kLeast = 4096;

final ZLibCodec _deflate = ZLibCodec();
final _random = Random.secure();

/// The key of a delta. It starts with a letter, or the database would answer
/// with a list.
String deltaKey(int rev) => 'r${'$rev'.padLeft(9, '0')}';

/// So many random [bytes] as hex.
String randomHex(int bytes) => [
  for (var i = 0; i < bytes; i++)
    _random.nextInt(256).toRadixString(16).padLeft(2, '0'),
].join();

/// [value] as the base64 of its deflated JSON.
String packed(Object? value) =>
    base64.encode(_deflate.encode(utf8.encode(jsonEncode(value))));

/// The value that [packed] made [z] of.
Object? unpacked(String z) =>
    jsonDecode(utf8.decode(_deflate.decode(base64.decode(z))));

/// [result] with its data packed (`z`) in place of `data` when that is shorter.
Json answerOf(Json result) {
  if (!result.containsKey('data')) return result;
  final z = packed(result['data']);
  if (z.length >= jsonEncode(result['data']).length) return result;
  return {...result, 'z': z}..remove('data');
}

/// [value] as the database keeps it: no null members and no empty objects.
Object? pruned(Object? value) {
  if (value is! Json) return value;
  final out = <String, Object?>{
    for (final MapEntry(:key, :value) in value.entries) key: ?pruned(value),
  };
  return out.isEmpty ? null : out;
}

/// The last written value of one node, and its deltas in the tree.
class Packs {
  /// Nothing is known yet: the next write is a pack.
  const new(this.name)
    : value = null,
      id = '',
      size = 0,
      at = 0,
      sizes = const {};

  const new _(
    this.name, {
    required this.value,
    required this.id,
    required this.size,
    required this.at,
    required this.sizes,
  });

  /// The node.
  final String name;

  /// What it holds.
  final Object? value;

  /// Names [value]; empty while nothing is known.
  final String id;

  /// How long the pack is.
  final int size;

  /// The rev of the pack.
  final int at;

  /// How long each delta is, by its rev, the oldest first.
  final Map<int, int> sizes;

  /// Carries on from the tree: the last worker stopped at [rev]. What does not
  /// fit is packed anew.
  Future<Packs> load(RtdbClient db, int rev) async {
    final root = db.layout.root;
    final pack = await db.get('$root/pack/$name');
    final found = switch (await db.get('$root/delta/$name')) {
      final Json rows => rows,
      _ => const <String, Object?>{},
    };
    final sizes = {
      for (final key in found.keys.toList()..sort())
        if (found[key] case final Json delta)
          int.parse(key.substring(1)): switch (delta['z']) {
            final String z => z.length,
            _ => 0,
          },
    };
    final anew = Packs._(
      name,
      value: null,
      id: '',
      size: 0,
      at: 0,
      sizes: sizes,
    );
    if (pack
        case {
          'z': final String z,
          'id': final String first,
          'rev': final int at,
        }
        when at <= rev) {
      try {
        var value = unpacked(z);
        var id = first;
        for (var step = at + 1; step <= rev; step++) {
          final delta = found[deltaKey(step)];
          if (delta
              case {
                'was': final String was,
                'z': final String change,
                'id': final String next,
              }
              when was == id) {
            value = apply(value, unpacked(change));
            id = next;
          } else {
            return anew;
          }
        }
        return Packs._(
          name,
          value: value,
          id: id,
          size: z.length,
          at: at,
          sizes: sizes,
        );
      } on FormatException {
        return anew; // Not readable, or a patch that does not fit.
      }
    }
    return anew;
  }

  /// The writes that make [next] the [rev] of this node, and the state after
  /// them; null when nothing changed.
  ({Json writes, Packs after})? step(Object? next, int rev) {
    final now = pruned(next);
    final isKnown = id.isNotEmpty;
    final change = isKnown ? diff(value, now) : null;
    if (isKnown && change == null) return null;

    final name = randomHex(8);
    final counted = max(size, kLeast);
    var z = isKnown ? packed(change) : '';
    // A phone keeps what a wrong patch makes of its copy, so one that does not
    // give the value is never sent.
    if (z.length > counted * kShare ||
        (z.isNotEmpty && !isSame(apply(value, change), now))) {
      z = '';
    }
    return z.isEmpty
        ? _whole(now, rev, name, {}, gone: sizes.keys)
        : _delta(now, rev, name, z);
  }

  ({Json writes, Packs after}) _delta(
    Object? now,
    int rev,
    String id,
    String z,
  ) {
    final all = {...sizes, rev: z.length};
    final writes = <String, Object?>{
      'delta/$name/${deltaKey(rev)}': {'id': id, 'was': this.id, 'z': z},
    };
    final since = [
      for (final MapEntry(:key, :value) in all.entries)
        if (key > at) value,
    ].fold(0, (sum, length) => sum + length);
    if (since > max(size, kLeast) * kShare) {
      return _whole(now, rev, id, all, writes: writes);
    }
    return _after(now, rev, id, all, writes: writes, size: size, at: at);
  }

  /// Writes a new pack. No phone gets over the revs in [gone] by deltas.
  ({Json writes, Packs after}) _whole(
    Object? now,
    int rev,
    String id,
    Map<int, int> kept, {
    Json writes = const {},
    Iterable<int> gone = const [],
  }) {
    final z = packed(now);
    return _after(
      now,
      rev,
      id,
      kept,
      writes: {
        ...writes,
        'pack/$name': {'rev': rev, 'id': id, 'z': z},
      },
      gone: gone,
      size: z.length,
      at: rev,
    );
  }

  ({Json writes, Packs after}) _after(
    Object? now,
    int rev,
    String id,
    Map<int, int> kept, {
    required Json writes,
    required int size,
    required int at,
    Iterable<int> gone = const [],
  }) {
    final left = {...kept};
    final old = [...gone];
    var total = left.values.fold(0, (sum, length) => sum + length);
    for (final step in left.keys.toList()..sort()) {
      if (step > at || total <= max(size, kLeast)) break;
      total -= left.remove(step)!;
      old.add(step);
    }
    return (
      writes: {
        ...writes,
        for (final step in old) 'delta/$name/${deltaKey(step)}': null,
        'rev/from/$name': [rev + 1, ...left.keys].reduce(min),
      },
      after: Packs._(name, value: now, id: id, size: size, at: at, sizes: left),
    );
  }
}

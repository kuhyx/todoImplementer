import 'dart:async';
import 'dart:convert';
import 'dart:io' show ZLibEncoder;

import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:rtdb_relay/rtdb_relay.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/layout.dart';
import 'package:todo_implementer/sync/local_copy.dart';
import 'package:todo_implementer/sync/snap_reader.dart';

/// [value] as `server/todoimpl/relay/packs.py` packs it.
String packed(Object? value) =>
    base64Encode(ZLibEncoder().convert(utf8.encode(jsonEncode(value))));

/// Writes [value] as the pack of [name] at [rev] into a [tree] by full path.
void putPack(Map<String, Object?> tree, String name, Json? value, int rev) {
  tree[fullPath('rev')] = {
    ...?tree[fullPath('rev')] as Map<String, Object?>?,
    name: rev,
  };
  tree[fullPath('pack/$name')] = value == null
      ? null
      : {'rev': rev, 'id': '$name$rev', 'z': packed(value)};
}

/// The worker's nodes in a fake database, read through a real client.
class RelayDb {
  /// `pack`, `delta` and `rev`, as the worker writes them.
  final tree = <String, dynamic>{
    'rev': <String, dynamic>{'from': <String, dynamic>{}},
    'pack': <String, dynamic>{},
    'delta': <String, dynamic>{},
  };

  /// What was read, below the root.
  final asked = <String>[];

  /// When false every read is an HTTP 500.
  bool up = true;

  /// While set, every read waits for it.
  Completer<void>? held;

  late final client = RtdbClient(
    layout: kTodoImplLayout,
    databaseUrl: 'https://db.example',
    idToken: () async => 'tok',
    httpClient: MockClient((req) async {
      final path = req.url.path
          .replaceAll('.json', '')
          .substring(fullPath('').length + 1);
      asked.add(path);
      await held?.future;
      if (!up) return http.Response('boom', 500);
      if (req.method != 'GET') return http.Response(req.body, 200);
      Object? node = tree;
      for (final part in path.split('/')) {
        node = node is Json ? node[part] : null;
      }
      final from = req.url.queryParameters['startAt'];
      if (from != null && node is Json) {
        final first = jsonDecode(from) as String;
        node = {
          for (final MapEntry(:key, :value) in node.entries)
            if (key.compareTo(first) >= 0) key: value,
        };
      }
      return http.Response.bytes(utf8.encode(jsonEncode(node)), 200);
    }),
  );

  /// A reader of these nodes.
  SnapReader reader([LocalCopy? local]) => SnapReader(client, local: local);

  Json _at(String key) => tree[key] as Json;

  /// The rev of [name] now.
  int rev(String name) => _at('rev')[name] as int? ?? 0;

  /// Writes [value] as a new pack; returns its rev.
  int pack(String name, Json? value) {
    final rev = this.rev(name) + 1;
    _at('rev')[name] = rev;
    (_at('rev')['from'] as Json)[name] = rev + 1;
    _at('delta').remove(name);
    _at('pack')[name] = value == null
        ? null
        : {'rev': rev, 'id': '$name$rev', 'z': packed(value)};
    return rev;
  }

  /// Writes [patch] as the next delta; returns its rev.
  int delta(String name, List<Object?> patch, {String? was, String? z}) {
    final rev = this.rev(name) + 1;
    _at('rev')[name] = rev;
    final deltas =
        _at('delta').putIfAbsent(name, () => <String, dynamic>{}) as Json;
    if (deltas.isEmpty) (_at('rev')['from'] as Json)[name] = rev;
    deltas[deltaKey(rev)] = {
      'id': '$name$rev',
      'was': was ?? '$name${rev - 1}',
      'z': z ?? packed(patch),
    };
    return rev;
  }

  /// Removes the deltas of [name] before [rev], as the worker does.
  void drop(String name, int rev) {
    (_at('delta')[name] as Json).removeWhere(
      (key, _) => key.compareTo(deltaKey(rev)) < 0,
    );
    (_at('rev')['from'] as Json)[name] = rev;
  }
}

/// A patch that sets field `n` to [n].
List<Object?> setN(int n) => [
  1,
  {
    'n': [0, n],
  },
  <String>[],
];

/// A [LocalCopy] in memory; [full]: every write fails, as on a full disk.
class MemoryCopy implements LocalCopy {
  /// Creates the copy.
  new({this.full = false});

  /// Whether every write fails.
  final bool full;

  /// The kept nodes.
  final snaps = <String, Snap>{};

  /// The kept answers.
  final answers = <String, Json>{};

  void _write() {
    if (full) throw StateError('quota');
  }

  @override
  Json? board() => snapshot('board');

  @override
  Snap? snap(String name) => snaps[name];

  @override
  Future<void> saveSnap(String name, Snap snap) async {
    _write();
    snaps[name] = snap;
  }

  @override
  Json? detail(String card) => null;

  @override
  int? stamp(String card) => null;

  @override
  Future<void> saveDetail(String card, Json data, {int? stamp}) async =>
      _write();

  @override
  List<Json> outbox() => const [];

  @override
  Future<void> saveOutbox(List<Json> items) async => _write();

  @override
  Json? snapshot(String name) => snaps[name]?.value ?? answers[name];

  @override
  Future<void> saveSnapshot(String name, Json node) async {
    _write();
    answers[name] = node;
  }
}

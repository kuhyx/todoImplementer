import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:rtdb_relay/rtdb_relay.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/layout.dart';
import 'package:todo_implementer/sync/snap_log.dart';

/// A PC's log: every version sets `n`.
class _Pc {
  final log = <String, Json>{};
  Json? full;
  Json? snap;
  final reads = <String>[];
  bool dead = false;

  static String key(int rev) => 'r${'$rev'.padLeft(12, '0')}';

  /// Runs before each answer to a read of the whole value.
  void Function()? onFull;

  void write(int rev, {bool whole = false, String nonce = 'a'}) {
    final value = jsonEncode({'n': rev, 'same': 1});
    final head = {'rev': rev, 'n': '$nonce$rev'};
    final op = {
      'o': {
        's': {'n': rev},
      },
    };
    log[key(rev)] = whole ? {...head, 'f': 1} : {...head, 'j': jsonEncode(op)};
    if (whole) full = {...head, 'j': value};
  }

  late final client = RtdbClient(
    layout: kTodoImplLayout,
    databaseUrl: 'https://db.example',
    idToken: () async => 'tok',
    httpClient: MockClient((req) async {
      final path = req.url.path.split('/v1-e2e/').last.replaceAll('.json', '');
      reads.add(path);
      if (dead) throw http.ClientException('no network');
      if (path == 'log/board/full') onFull?.call();
      final from = req.url.queryParameters['startAt'];
      final Object? node = switch (path) {
        'log/board/full' => full,
        'log/board/d' => {
          for (final MapEntry(:key, :value) in log.entries)
            if (key.compareTo(jsonDecode(from!) as String) >= 0) key: value,
        },
        'snap/board' => snap,
        _ => fail(path),
      };
      return http.Response(jsonEncode(node), 200);
    }),
  );

  Future<Json?> read(Json? held, {int? rev}) {
    reads.clear();
    return readNode(client, 'board', held, rev: rev, logs: true);
  }
}

void main() {
  test('the first read is whole, a later one only what changed', () async {
    final pc = _Pc()
      ..write(1, whole: true)
      ..write(2);
    final held = await pc.read(null);
    expect(held, {'n': 2, 'same': 1, kHeldRev: 2, kHeldNonce: 'a2'});
    expect(pc.reads, ['log/board/full', 'log/board/d']);
    expect(await pc.read(held, rev: 2), held);
    pc
      ..write(3)
      ..write(4);
    final next = await pc.read(held, rev: 4);
    expect(next, {'n': 4, 'same': 1, kHeldRev: 4, kHeldNonce: 'a4'});
    expect(pc.reads, ['log/board/d']);
    expect(held!['n'], 2);
  });

  test('a log that does not lead on is read whole', () async {
    final pc = _Pc()..write(1, whole: true);
    final held = await pc.read(null);
    for (final change in <void Function()>[
      () => pc.write(2, whole: true),
      () => pc
        ..log.clear()
        ..write(5, whole: true),
      () => pc
        ..log.clear()
        ..write(1, whole: true, nonce: 'b')
        ..write(2, nonce: 'b'),
      () => pc
        ..log.clear()
        ..write(1)
        ..write(3, whole: true),
    ]) {
      change();
      final next = await pc.read(held);
      expect(pc.reads, ['log/board/d', 'log/board/full', 'log/board/d']);
      expect(next!['n'], next[kHeldRev]);
    }
  });

  test('a log begun anew during the read is read again', () async {
    final pc = _Pc()..write(1, whole: true);
    var left = 1;
    final old = pc.full;
    pc.onFull = () {
      if (left-- > 0) {
        pc
          ..log.clear()
          ..write(9, whole: true)
          ..full = old;
      } else {
        pc.write(9, whole: true);
      }
    };
    expect((await pc.read(null))!['n'], 9);
  });

  test('without a log, or behind the counter, snap is read', () async {
    final pc = _Pc()..snap = {'n': 7};
    expect(await pc.read(null, rev: 7), {'n': 7, kHeldRev: 7});
    expect(await pc.read(null), {'n': 7});
    pc.write(5, whole: true);
    expect(await pc.read(null, rev: 7), {'n': 7, kHeldRev: 7});
    pc.full = {'rev': 5, 'n': 'a5', 'j': '[]'};
    expect(await pc.read(null), {'n': 7});
    pc.full = {'rev': 5, 'n': 'a5', 'j': '{'};
    expect(await pc.read(null), {'n': 7});
    pc.full = {'rev': 5, 'n': 'a5'};
    expect(await pc.read(null), {'n': 7});
    pc.snap = null;
    expect(await pc.read(null), isNull);
    expect(await readNode(pc.client, 'board', null, logs: false), isNull);
  });

  test('a dead network does not make it read the whole node', () async {
    final pc = _Pc()..write(1, whole: true);
    final held = await pc.read(null);
    pc.dead = true;
    await expectLater(pc.read(held), throwsA(isA<Exception>()));
    expect(pc.reads, ['log/board/d']);
  });
}

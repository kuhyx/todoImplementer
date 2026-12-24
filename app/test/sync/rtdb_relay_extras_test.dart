import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:rtdb_relay/rtdb_relay.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/layout.dart';
import 'package:todo_implementer/sync/rtdb_board_relay.dart';

import '../support/fakes.dart';
import '../support/relay_db.dart';

void main() {
  late Map<String, Object?> tree;
  late Map<String, StreamController<Object?>> watches;
  late StreamController<int> revs;

  RtdbBoardRelay relay({bool seams = true}) => RtdbBoardRelay(
    client: RtdbClient(
      layout: kTodoImplLayout,
      databaseUrl: 'https://db.example',
      idToken: () async => 'tok',
      httpClient: MockClient((req) async {
        final path = req.url.path.replaceAll('.json', '').substring(1);
        if (req.method == 'PUT') {
          tree[path] = jsonDecode(req.body);
          return http.Response(req.body, 200);
        }
        return http.Response(jsonEncode(tree[path]), 200);
      }),
    ),
    dev: 'dev1',
    watch: (rid) => (watches[rid] = StreamController<Object?>()).stream,
    moves: () => const Stream.empty(),
    revOf: seams
        ? (key) => key == 'merges' ? revs.stream : const Stream.empty()
        : null,
  );

  setUp(() {
    tree = {};
    watches = {};
    revs = StreamController<int>();
  });

  test('merges: first snapshot, then each rev move', () async {
    putPack(tree, 'merges', {
      'suggestions': [mergeJson('aaaaaaaaaaaa')],
    }, 1);
    final seen = <int>[];
    final sub = relay().merges().listen((m) => seen.add(m.length));
    await pumpEventQueue();
    putPack(tree, 'merges', null, 2);
    revs.add(2);
    await pumpEventQueue();
    expect(seen, [1, 0]);
    unawaited(sub.cancel());
  });

  test('default seams: merges once', () async {
    final r = relay(seams: false);
    expect(await r.merges().toList(), [isEmpty]);
  });

  test('[T2313] a request with no answer times out, stops watching', () async {
    final out = await relay().send('task_detail', {
      'card': 'c1',
    }, timeout: const Duration(milliseconds: 20));
    expect(out, isA<RelayFailed>());
    expect((out as RelayFailed).code, 'timeout');
    expect(out.retry, isTrue);
    expect(watches.values.single.hasListener, isFalse);
  });
}

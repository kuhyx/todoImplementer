import 'dart:async';
import 'dart:convert';
import 'dart:math';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:rtdb_relay/rtdb_relay.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/layout.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/rtdb_board_relay.dart';

import '../support/fakes.dart';
import '../support/relay_db.dart';

const _db = 'https://db.example';

void main() {
  late Map<String, Object?> tree;
  late List<(String, String)> calls;
  late Map<String, StreamController<Object?>> watches;
  late StreamController<int> moves;
  var putFails = false;
  var drops = 0;
  var hangs = false;

  RtdbBoardRelay relay({Duration gap = Duration.zero}) => RtdbBoardRelay(
    client: RtdbClient(
      layout: kTodoImplLayout,
      databaseUrl: _db,
      idToken: () async => 'tok',
      httpClient: MockClient((req) async {
        final path = req.url.path.replaceAll('.json', '').substring(1);
        calls.add((req.method, path));
        if (req.method == 'PUT') {
          if (hangs) await Completer<void>().future;
          if (drops-- > 0) {
            throw http.ClientException('connection abort', req.url);
          }
          if (putFails) return http.Response('nope', 500);
          tree[path] = jsonDecode(req.body);
          return http.Response(req.body, 200);
        }
        return http.Response(jsonEncode(tree[path]), 200);
      }),
    ),
    dev: 'dev1',
    watch: (rid) => (watches[rid] = StreamController<Object?>()).stream,
    moves: () => moves.stream,
    gap: gap,
    clock: () => DateTime.fromMillisecondsSinceEpoch(1000),
  );

  setUp(() {
    tree = {};
    calls = [];
    watches = {};
    moves = StreamController<int>();
    putFails = false;
    drops = 0;
    hangs = false;
  });

  test('send writes a sealed-path req and returns the result', () async {
    final r = relay();
    final out = r.send('task_ship', {'card': 'c'});
    await pumpEventQueue();
    final rid = watches.keys.single;
    final req = tree[fullPath('requests/$rid/req')]! as Map<String, dynamic>;
    expect(req['kind'], 'task_ship');
    expect(req['dev'], 'dev1');
    expect(req['sent_at'], 1000);
    expect(req['created'], {'.sv': 'timestamp'});
    expect(req['body'], {'card': 'c'});
    watches[rid]!
      ..add(null)
      ..add({'claim': <String, dynamic>{}})
      ..add({
        'result': {
          'ok': true,
          'at': 1,
          'for': 'task_ship',
          'data': {'x': 1},
        },
      })
      ..add({
        'result': {'ok': false},
      });
    final ok = await out as RelayOk;
    expect(ok.data, {'x': 1});
  });

  test('an answer the PC packed reads as the plain one', () async {
    final data = {
      'log': 'the same line\n' * 5000,
      'rows': [1, null, 'ż'],
    };
    for (final answer in [
      {'z': packed(data)},
      {'data': data},
    ]) {
      final out = relay().send('task_detail', const {'card': 'c'});
      await pumpEventQueue();
      final rid = watches.keys.last;
      final req = tree[fullPath('requests/$rid/req')]! as Map<String, dynamic>;
      expect(req['z'], 1);
      watches[rid]!.add({
        'result': <String, dynamic>{'ok': true, 'at': 1, ...answer},
      });
      expect((await out as RelayOk).data, data);
    }
  });

  test('a packed answer that is damaged is a failure to retry', () async {
    final out = relay().send('task_detail', const {'card': 'c'});
    await pumpEventQueue();
    watches.values.single.add({
      'result': <String, dynamic>{'ok': true, 'at': 1, 'z': 'AAAA'},
    });
    expect((await out as RelayFailed).retry, isTrue);
  });

  test('[T2603] the bare relay keeps no details', () {
    expect(relay().cachedDetail('c1'), isNull);
  });

  test('a failed PUT is an offline outcome, never a hang', () async {
    putFails = true;
    final out = await relay().send('task_go', const {}) as RelayFailed;
    expect((out.code, out.retry), ('offline', true));
  });

  test('a PUT the network dropped is sent again under the same rid', () async {
    drops = 1;
    final out = relay().send('task_go', const {'card': 'c'});
    // The second PUT comes after a short pause: on a busy PC a fixed wait of
    // 600 ms was too short.
    for (var i = 0; calls.length < 2 && i < 500; i++) {
      await Future<void>.delayed(const Duration(milliseconds: 10));
    }
    final rid = watches.keys.single;
    final path = fullPath('requests/$rid/req');
    expect(calls, [('PUT', path), ('PUT', path)]);
    watches[rid]!.add({
      'result': {'ok': true, 'at': 1},
    });
    expect(await out, isA<RelayOk>());
  });

  test('a request he cancelled is no offline one: it is not kept', () async {
    hangs = true;
    final load = LoadSteps();
    final out = load.run(() => relay().send('task_go', const {'card': 'c'}));
    await pumpEventQueue();
    load.running!.cancel!();
    expect(
      await out,
      isA<RelayFailed>().having((f) => f.code, 'code', 'cancelled'),
    );
  });

  test('a result ends a request whose PUT got no answer', () async {
    hangs = true;
    final load = LoadSteps();
    final out = load.run(() => relay().send('task_go', const {'card': 'c'}));
    await pumpEventQueue();
    watches.values.single.add({
      'result': {'ok': true, 'at': 1},
    });
    expect(await out, isA<RelayOk>());
  });

  test('a lasting network failure never shows the login token', () async {
    drops = 9;
    final out = await relay().send('task_go', const {}) as RelayFailed;
    expect(out.code, 'offline');
    expect(out.error, contains('connection abort'));
    expect(out.error, isNot(contains('auth=')));
  });

  test('boards: refresh request, first snapshot, then each move', () async {
    putPack(tree, 'board', boardJson([card('a')]), 1);
    final r = relay();
    final seen = <String>[];
    final sub = r.boards().listen((b) => seen.add(b.tasks.single.id));
    await pumpEventQueue();
    expect(calls.where((c) => c.$1 == 'PUT').single.$2, contains('requests'));
    expect(seen, ['a']);
    putPack(tree, 'board', boardJson([card('b')]), 2);
    moves.add(2);
    await pumpEventQueue();
    putPack(tree, 'board', null, 3);
    moves.add(3);
    await pumpEventQueue();
    expect(seen, ['a', 'b']);
    unawaited(sub.cancel());
  });

  test('a write shows its board before the gap is over', () async {
    putPack(tree, 'board', boardJson([card('a')]), 1);
    final r = relay(gap: const Duration(minutes: 1));
    final seen = <String>[];
    final sub = r.boards().listen((b) => seen.add(b.tasks.single.id));
    await pumpEventQueue();
    putPack(tree, 'board', boardJson([card('b')]), 2);
    Future<void> answer(String kind) async {
      final out = r.send(kind, const {'card': 'c'});
      await pumpEventQueue();
      watches.values.last.add({
        'result': {'ok': true, 'at': 1},
      });
      await out;
      await pumpEventQueue();
    }

    moves.add(2);
    await answer('task_detail');
    expect(seen, ['a']);
    await answer('task_ship');
    expect(seen, ['a', 'b']);
    unawaited(sub.cancel());
  });

  test('no first snapshot: waits for the first move', () async {
    final r = relay();
    final seen = <String>[];
    final sub = r.boards().listen((b) => seen.add(b.build));
    await pumpEventQueue();
    expect(seen, isEmpty);
    unawaited(sub.cancel());
  });

  test('live wiring builds hub and rev watcher on one stream', () {
    final client = RtdbClient(
      layout: kTodoImplLayout,
      databaseUrl: _db,
      idToken: () async => 'tok',
      httpClient: MockClient((_) async => http.Response('null', 200)),
    );
    final r = RtdbBoardRelay.live(
      client: client,
      stream: RtdbStream(client),
      dev: 'd',
    );
    expect(r.dev, 'd');
    expect(r.watch('x'), isA<Stream<Object?>>());
    expect(r.moves(), isA<Stream<int>>());
  });

  // kuhy, 2026-12-25: "it says "done" byt it is jn inprogress mode": the list
  // heard no change while the phone kept asking for card details.
  test('the phone hears the board while a request runs', () {
    TestWidgetsFlutterBinding.ensureInitialized();
    final client = RtdbClient(
      layout: kTodoImplLayout,
      databaseUrl: _db,
      idToken: () async => 'tok',
      httpClient: MockClient((_) async => http.Response('null', 200)),
    );
    for (final browser in [false, true]) {
      final stream = RtdbStream(client);
      final hub = RequestHub(stream, 'requests');
      final rev = revWatcher(stream, hub, browser: browser);
      final board = rev.changesOf('board').listen((_) {});
      expect(rev.listening, isTrue);
      final request = hub.watch('r1').listen((_) {});
      expect(rev.listening, !browser);
      unawaited(request.cancel());
      unawaited(board.cancel());
    }
  });

  test('outcomeOf maps ok and refusals', () {
    expect(outcomeOf({'ok': true}), isA<RelayOk>());
    final f = outcomeOf({
      'ok': false,
      'code': 'disabled',
      'error': 'e',
      'retry': true,
    }) as RelayFailed;
    expect((f.code, f.error, f.retry), ('disabled', 'e', true));
    final bare = outcomeOf(const {}) as RelayFailed;
    expect((bare.code, bare.retry), ('internal', false));
  });

  test('ulid: 26 Crockford chars, time-ordered', () {
    final a = ulid(
      now: DateTime.fromMillisecondsSinceEpoch(1),
      random: Random(1),
    );
    final b = ulid(now: DateTime.fromMillisecondsSinceEpoch(2));
    expect(a, hasLength(26));
    expect(a.compareTo(b), lessThan(0));
    expect(ulid(), matches(RegExp(r'^[0-9A-HJKMNP-TV-Z]{26}$')));
  });
}

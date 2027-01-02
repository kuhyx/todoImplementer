import 'dart:convert';
import 'dart:math';

import 'package:phone_relay/src/connection.dart';
import 'package:phone_relay/src/packs.dart';
import 'package:phone_relay/src/signals.dart';
import 'package:phone_relay/src/tree_diff.dart';
import 'package:phone_relay/src/wake.dart';
import 'package:rtdb_relay_dart/rtdb_relay_pc.dart';
import 'package:rtdb_relay_dart/rtdb_relay_testing.dart';
import 'package:test/test.dart';

import 'world.dart';

const Json _start = {
  'card': 'abcd1234-0',
  'args': {'text': 'go'},
};

void main() {
  test('a click runs once, as a click of the page', () async {
    final world = await World.make();
    await world.serve();
    final rid = await world.ask('task_start', _start);
    final result = await world.result(rid);
    expect(result, containsPair('ok', true));
    expect(result['data'], {'count': 1});
    final post = world.board.posts.single;
    expect(post.path, '/api/task/abcd1234-0/start');
    expect(jsonDecode(post.body), {'text': 'go'});
    expect(post.headers.value('X-Todoimpl-Token'), 'board-token');
    expect(post.headers.value('X-Todoimpl-Via'), 'phone');
    expect(
      post.headers.value('Origin'),
      'http://127.0.0.1:${world.board.port}',
    );
    final raw = world.db.at(world.path('requests/$rid/result'))! as Json;
    expect(raw.keys.toSet(), {kSealedKey, 'at'});
    expect(world.said, contains((Banner.relay, null)));
  });

  test('a new worker answers an old click from the done-log', () async {
    final world = await World.make();
    final first = await world.serve();
    final rid = await world.ask('task_start', _start);
    final result = await world.result(rid);
    await first.stop();
    world.db
      ..write(world.path('requests/$rid/result'), null)
      ..write(world.path('requests/$rid/claim'), null);
    await world.serve();
    expect((await world.result(rid))['data'], result['data']);
    expect(world.board.posts, hasLength(1));
  });

  test('a read goes out packed to an app that can read it', () async {
    final world = await World.make();
    world.board.pages['/api/task/abcd1234-0'] = {'text': 'long ' * 400};
    await world.serve();
    const body = {'card': 'abcd1234-0'};
    final rid = await world.ask('task_detail', body, more: {'z': 1});
    final result = await world.result(rid);
    expect(result.containsKey('data'), isFalse);
    expect(unpacked(result['z']! as String), {'text': 'long ' * 400});
    final gone = await world.ask('task_issues', body);
    expect(await world.result(gone), containsPair('code', 'not_found'));
  });

  test('what the guards stop never reaches the board', () async {
    final world = await World.make();
    await world.serve();
    Future<Object?> code(
      String kind,
      Json body, [
      Json more = const {},
    ]) async =>
        (await world.result(await world.ask(kind, body, more: more)))['code'];
    expect(await code('board_wipe', {}), 'unknown_kind');
    expect(await code('task_start', {'card': '../x'}), 'bad_request');
    expect(await code('task_start', _start, {'sent_at': 5}), 'expired');
    final plain = ulid(DateTime.now().millisecondsSinceEpoch, 99);
    world.db.write(world.path('requests/$plain/req'), {'kind': 'task_start'});
    expect(await world.result(plain), containsPair('code', 'unsealed'));
    expect(world.board.posts, isEmpty);

    for (var i = 0; i < 30; i++) {
      expect(await code('task_start', _start), isNull);
    }
    expect(await code('task_start', _start), 'rate_limited');
  });

  test('at night the phone gets nothing', () async {
    final world = await World.make({'TODOIMPL_NIGHT': '00:00-23:59'});
    await world.serve();
    final rid = await world.ask('task_start', _start);
    expect(await world.result(rid), containsPair('code', 'disabled'));
  }, skip: DateTime.now().hour == 23 && DateTime.now().minute == 59);

  test('a phone that follows the deltas shows what the board says', () async {
    final world = await World.make();
    final random = Random(3);
    final rows = [
      for (var i = 0; i < 60; i++)
        {'id': 's$i', 'text': '${random.nextDouble()}', 'none': null},
    ];
    world.board.pages['/api/sessions'] = {'sessions': rows};
    await world.serve();
    Future<void> looks() async {
      final body = <String, Object?>{};
      await world.result(await world.ask('snapshot_refresh', body));
      final page = jsonDecode(jsonEncode(world.board.pages['/api/sessions']));
      expect(await world.shown('sessions'), pruned(page));
    }

    await looks();
    for (var round = 0; round < 40; round++) {
      switch (random.nextInt(4)) {
        case 0 when rows.length > 1:
          rows.removeAt(random.nextInt(rows.length));
        case 1:
          rows.insert(random.nextInt(rows.length), {'id': 'n$round'});
        case 2:
          rows.shuffle(random);
        case _:
          rows[random.nextInt(rows.length)]['text'] = '$round';
      }
      await looks();
    }
    final held = world.db.at(world.path('delta/sessions'))! as Json;
    expect(held.length, lessThan(41));
  });

  test('a new worker carries on from the tree', () async {
    final world = await World.make();
    final first = await world.serve();
    await eventually(() => world.db.at(world.path('rev/merges')) == 1);
    await first.stop();
    world.board.pages['/api/usage'] = {'used': 2};
    await world.serve();
    await eventually(() => world.db.at(world.path('rev/usage')) == 2);
    expect(world.db.at(world.path('rev/merges')), 1);
    expect(await world.shown('usage'), {'used': 2});
  });

  test('a card that asks wakes the phone that wants it', () async {
    final world = await World.make();
    await world.serve();
    final rid = await world.ask('notify_test', {});
    expect(await world.result(rid), containsPair('code', 'not_found'));
    final client = world.path('presence/clients/$device');
    await world.phone.put(client, {'notify': true, 'seen': kServerTime});
    final again = await world.ask('notify_test', {});
    expect(await world.result(again), containsPair('ok', true));
    final node = world.db.at(kWakeNode)! as Json;
    expect(node['data'], containsPair('quiet', '0'));
    expect((node['data']! as Json)['news'], (node['data']! as Json)['at']);
  });

  test('old requests leave, answered ones sooner', () async {
    final world = await World.make();
    final now = DateTime.now();
    String rid(Duration age, int count) =>
        ulid(now.subtract(age).millisecondsSinceEpoch, count);
    final old = rid(const Duration(hours: 25), 1);
    final answered = rid(const Duration(hours: 2), 2);
    final open = rid(const Duration(hours: 2), 3);
    final fresh = rid(const Duration(minutes: 2), 4);
    for (final each in [old, answered, open, fresh]) {
      world.db.write(world.path('requests/$each'), {
        'req': {'x': 1},
        if (each != open) 'result': {'x': 1},
      });
    }
    await world.serve();
    final left = world.db.at(world.path('requests'))! as Json;
    expect(left.keys, unorderedEquals([open, fresh]));
  });

  test('a database that fails is told, and served again', () async {
    final world = await World.make();
    final rev = 'GET ${world.path('rev')}';
    world.db.failing[rev] = 503;
    world.begin();
    await eventually(() => world.said.any((each) => each.$2 != null));
    expect(world.said.first.$1.name, 'relay');
    world.db.failing.remove(rev);
    await eventually(() => world.said.contains((Banner.relay, null)));
  });

  test('only the live tree or a sandbox is served', () {
    String at(String name) =>
        Connection({'TODOIMPL_RELAY_NAMESPACE': name}).namespace;
    expect(at(''), isEmpty);
    expect(at('sandbox/slot1'), 'sandbox/slot1');
    expect(() => at('sandbox/'), throwsA(isA<SetupError>()));
    expect(() => at('live'), throwsA(isA<SetupError>()));
    expect(() => const Connection({}).passphrase(), throwsA(isA<SetupError>()));
  });
}

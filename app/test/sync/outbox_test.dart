// T2604: a new task or a note written with no network was lost: the relay
// PUT failed, the sheet showed a refusal and kuhy had to type it again. A
// write whose PUT never reached the RTDB now lands in an on-disk outbox,
// shows on the board at once as a queued card, and is sent on the next sync.
import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/local_copy.dart';
import 'package:todo_implementer/sync/offline_relay.dart';

import '../support/fakes.dart';

const _offline = RelayFailed(code: 'offline', error: 'down', retry: true);

void main() {
  late SharedPreferences prefs;

  setUp(() async {
    SharedPreferences.setMockInitialValues({});
    prefs = await SharedPreferences.getInstance();
  });

  OfflineRelay restart(FakeRelay inner) =>
      OfflineRelay(inner, PrefsLocalCopy(prefs));

  Json task(String title) => {
    'args': {'repo': 'kuhyx/demo', 'title': title},
  };

  test('[T2604] an offline new task is kept, shown and sent later', () async {
    final offline = FakeRelay()..outcomes['new_task'] = _offline;
    final out = await restart(offline).send('new_task', task('buy milk'));
    expect(out, isA<RelayOk>());
    expect((out as RelayOk).data['queued'], isTrue);
    final back = FakeRelay();
    final relay = restart(back);
    final seen = <Board>[];
    final sub = relay.boards().listen(seen.add);
    back.push(boardJson([card('c1')]));
    await pumpEventQueue();
    final sent = [
      for (final s in back.sent)
        if (s.$1 == 'new_task') s.$2,
    ];
    expect(sent, [task('buy milk')]);
    back.push(boardJson([card('c1')]));
    await pumpEventQueue();
    await sub.cancel();
    final queued = seen.first.tasks.where((t) => t.status == 'unsent');
    expect(queued.single.title, 'buy milk');
    expect(seen.last.tasks.where((t) => t.status == 'unsent'), isEmpty);
    expect(back.sent.where((s) => s.$1 == 'new_task'), hasLength(1));
  });

  test('[T2604] a kept board shows the queued task with no network', () async {
    final offline = FakeRelay()..outcomes['task_send'] = _offline;
    final relay = restart(offline);
    await relay.send('new_task', task('a'));
    offline.outcomes['new_task'] = _offline;
    await relay.send('new_task', task('b'));
    expect(
      await relay.send('task_send', {
        'card': 'c1',
        'args': {'text': 'hi'},
      }),
      isA<RelayOk>(),
    );
    await prefs.setString('local.board', '{"tasks": []}');
    final shown = await restart(FakeRelay()).boards().first;
    expect(shown.tasks.map((t) => t.title), ['b']);
  });

  test('[T2604] a refusal or a timeout is never queued', () async {
    final inner = FakeRelay()
      ..outcomes['new_task'] = const RelayFailed(code: 'timeout', error: 't');
    final relay = restart(inner);
    expect(await relay.send('new_task', task('x')), isA<RelayFailed>());
    inner.outcomes['start'] = _offline;
    expect(await relay.send('start', {'card': 'c1'}), isA<RelayFailed>());
    expect(PrefsLocalCopy(prefs).outbox(), isEmpty);
  });

  test('[T2604] a send still offline stays queued, in order', () async {
    final inner = FakeRelay()..outcomes['new_task'] = _offline;
    final relay = restart(inner);
    await relay.send('new_task', task('one'));
    await relay.send('new_task', task('two'));
    final sub = relay.boards().listen((_) {});
    inner.push(boardJson(const []));
    await pumpEventQueue();
    expect(PrefsLocalCopy(prefs).outbox().map((q) => q['kind']), [
      'new_task',
      'new_task',
    ]);
    inner.outcomes['new_task'] = const RelayFailed(code: 'bad', error: 'no');
    inner.push(boardJson(const []));
    await pumpEventQueue();
    await sub.cancel();
    expect(PrefsLocalCopy(prefs).outbox(), isEmpty);
  });

  test('[C7] a task sent offline shows its unsent card at once, with no '
      'relaunch', () async {
    await prefs.setString('local.board', '{"tasks": []}');
    final offline = FakeRelay()..outcomes['new_task'] = _offline;
    final relay = restart(offline);
    final seen = <Board>[];
    final sub = relay.boards().listen(seen.add);
    await pumpEventQueue();
    final before = seen.length;
    await relay.send('new_task', task('backupProbeA'));
    await pumpEventQueue();
    expect(seen.length, before + 1);
    expect(seen.last.tasks.map((t) => (t.title, t.status)), [
      ('backupProbeA', 'unsent'),
    ]);
    await sub.cancel();
  });

  test('[C18] a session prompt sent offline is kept, listed as unsent and '
      'delivered once with the id of its first try', () async {
    const id = 'aaaaaaaa-0000-4000-8000-000000000001';
    final body = {
      'args': {
        'id': id,
        'text': 'now say ping',
        'images': [
          {'data_b64': 'AAA'},
        ],
      },
    };
    final offline = FakeRelay()
      ..outcomes['session_send'] = _offline
      ..outcomes['session_new'] = _offline;
    final first = restart(offline);
    final out = await first.send('session_send', body);
    expect((out as RelayOk).data['queued'], isTrue);
    await first.send('session_new', {
      'args': {
        'repo': 'kuhyx/demo',
        'model': 'claude-sonnet-5-5',
        'text': 'go',
      },
    });
    expect(first.queued().map((q) => q['kind']), [
      'session_send',
      'session_new',
    ]);
    final rid = offline.rids.first;
    expect(rid, isNotNull);
    final back = FakeRelay();
    final relay = restart(back);
    final sub = relay.boards().listen((_) {});
    back.push(boardJson(const []));
    await pumpEventQueue();
    back.push(boardJson(const []));
    await pumpEventQueue();
    await sub.cancel();
    final sends = [
      for (final (i, s) in back.sent.indexed)
        if (s.$1 == 'session_send') (s.$2, back.rids[i]),
    ];
    expect(sends, hasLength(1));
    expect(sends.single.$1, body);
    expect(sends.single.$2, rid);
    expect(back.sent.where((s) => s.$1 == 'session_new'), hasLength(1));
    expect(relay.queued(), isEmpty);
  });

  test('[C18] a kept entry whose id is no ULID (never claimed by the worker, '
      'so it would wait for good and freeze every list) is sent once under a '
      'fresh ULID', () async {
    await PrefsLocalCopy(prefs).saveOutbox([
      {'kind': 'new_task', 'body': task('seeded'), 'id': 'seed-req-1'},
      {'kind': 'new_task', 'body': task('after'), 'id': ulid()},
    ]);
    final back = FakeRelay();
    final relay = restart(back);
    final sub = relay.boards().listen((_) {});
    back.push(boardJson(const []));
    await pumpEventQueue();
    await sub.cancel();
    final sends = [
      for (final (i, s) in back.sent.indexed)
        if (s.$1 == 'new_task') back.rids[i],
    ];
    expect(sends, hasLength(2));
    expect(sends.every((rid) => rid != null && isUlid(rid)), isTrue);
    expect(relay.queued(), isEmpty);
    expect(isUlid('seed-req-1'), isFalse);
  });
}

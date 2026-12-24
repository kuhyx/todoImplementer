import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:rtdb_relay/rtdb_relay.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/layout.dart';
import 'package:todo_implementer/sync/local_copy.dart';
import 'package:todo_implementer/sync/sessions_feed.dart';
import 'package:todo_implementer/sync/snap_log.dart';

import '../support/fakes.dart';
import '../support/session_fakes.dart';

void main() {
  _transcriptTests();
  test('the feed reads snap/sessions now and on every rev move', () async {
    final tree = <String, Object?>{};
    final moves = StreamController<int>.broadcast();
    final client = RtdbClient(
      layout: kTodoImplLayout,
      databaseUrl: 'https://db.example',
      idToken: () async => 'tok',
      httpClient: MockClient(
        (req) async => http.Response(
          jsonEncode(tree[req.url.path.replaceAll('.json', '').substring(1)]),
          200,
        ),
      ),
    );
    final path = fullPath('snap/sessions');
    tree[path] = listJson([sessionJson(title: 'one')]);
    final got = <String>[];
    final sub = rtdbSessionsFeed(
      client: client,
      moves: moves.stream,
    )().listen((l) => got.add(l.sessions.map((s) => s.title).join()));
    await pumpEventQueue();
    tree[path] = null; // a gap: nothing published yet reads as no list
    moves.add(1);
    await pumpEventQueue();
    tree[path] = listJson([sessionJson(title: 'two')]);
    moves.add(2);
    await pumpEventQueue();
    expect(got, ['one', 'two']);
    unawaited(sub.cancel());

    tree[path] = null;
    final empty = await rtdbSessionsFeed(
      client: client,
      moves: const Stream<int>.empty(),
    )().toList();
    expect(empty, isEmpty);
  });

  test(
    'a kept snapshot comes first and a failed read keeps the stream',
    () async {
      final moves = StreamController<int>.broadcast();
      final local = _FakeLocalCopy()
        ..store['sessions'] = listJson([sessionJson(title: 'kept')]);
      var answer = 500;
      final client = RtdbClient(
        layout: kTodoImplLayout,
        databaseUrl: 'https://db.example',
        idToken: () async => 'tok',
        httpClient: MockClient(
          (_) async => answer == 500
              ? http.Response('boom', 500)
              : http.Response(
                  jsonEncode(listJson([sessionJson(title: 'fresh')])),
                  200,
                ),
        ),
      );
      final got = <String>[];
      final sub = rtdbSessionsFeed(
        client: client,
        moves: moves.stream,
        local: local,
      )().listen((l) => got.add(l.sessions.map((s) => s.title).join()));
      await pumpEventQueue();
      expect(got, ['kept']);
      answer = 200;
      moves.add(1);
      await pumpEventQueue();
      expect(got, ['kept', 'fresh']);
      expect(
        (local.store['sessions']!['sessions'] as List)
            .cast<Json>()
            .single['title'],
        'fresh',
      );
      unawaited(sub.cancel());
    },
  );

  test('a kept list goes on from its version, whole reads none', () async {
    final moves = StreamController<int>.broadcast();
    Json entry(int rev, Json op) => {
      'rev': rev,
      'n': 'a$rev',
      'j': jsonEncode(op),
    };
    final log = <String, Json>{'r000000000001': entry(1, {})};
    final reads = <String>[];
    final client = RtdbClient(
      layout: kTodoImplLayout,
      databaseUrl: 'https://db.example',
      idToken: () async => 'tok',
      httpClient: MockClient((req) async {
        reads.add(req.url.path.split('/v1-e2e/').last);
        return http.Response(jsonEncode(log), 200);
      }),
    );
    final local = _FakeLocalCopy()
      ..store['sessions'] = {
        ...listJson([sessionJson(title: 'one')]),
        kHeldRev: 1,
        kHeldNonce: 'a1',
      };
    final got = <String>[];
    final sub = rtdbSessionsFeed(
      client: client,
      moves: moves.stream,
      local: local,
    )().listen((l) => got.add(l.sessions.single.title));
    await pumpEventQueue();
    expect(got, ['one']);
    log['r000000000002'] = entry(2, {
      'o': {
        's': {
          'sessions': [sessionJson(title: 'two')],
        },
      },
    });
    moves.add(2);
    await pumpEventQueue();
    expect(got, ['one', 'two']);
    expect(local.store['sessions']![kHeldRev], 2);
    expect(reads.toSet(), {'log/sessions/d.json'});
    unawaited(sub.cancel());
  });

  test('a paused feed reads nothing, then once for all it missed', () async {
    final moves = StreamController<int>.broadcast();
    var reads = 0;
    Completer<void>? held;
    final client = RtdbClient(
      layout: kTodoImplLayout,
      databaseUrl: 'https://db.example',
      idToken: () async => 'tok',
      httpClient: MockClient((req) async {
        if (!req.url.path.contains('/snap/')) return http.Response('null', 200);
        reads++;
        await held?.future;
        return http.Response(
          jsonEncode(listJson([sessionJson(title: '$reads')])),
          200,
        );
      }),
    );
    final got = <String>[];
    final sub = rtdbSessionsFeed(
      client: client,
      moves: moves.stream,
    )().listen((l) => got.add(l.sessions.single.title));
    await pumpEventQueue();
    sub.pause();
    for (var i = 1; i < 6; i++) {
      moves.add(i);
      await pumpEventQueue();
    }
    expect(reads, 1);
    sub.resume();
    await pumpEventQueue();
    expect(got, ['1', '2']);

    sub.pause();
    sub.resume(); // nothing moved meanwhile
    await pumpEventQueue();
    expect(reads, 2);

    held = Completer(); // moves during a slow read are one more read
    [6, 7, 8, 9].forEach(moves.add);
    await pumpEventQueue();
    held.complete();
    await pumpEventQueue();
    expect(reads, 4);
    unawaited(sub.cancel());
  });

  test('bodies: one id or many, mark done or null, kinds', () {
    expect(sessionBody(SessionVerb.resume, ['a']), {
      'args': {'id': 'a'},
    });
    expect(sessionBody(SessionVerb.mark, ['a', 'b']), {
      'args': {
        'ids': ['a', 'b'],
        'mark': 'done',
      },
    });
    expect(sessionBody(SessionVerb.mark, ['a'], unmark: true), {
      'args': {'id': 'a', 'mark': null},
    });
    expect(SessionVerb.delete.kind, 'session_delete');
    expect(SessionVerb.handoff.kind, 'session_handoff');
    expect(sessionBody(SessionVerb.handoff, ['a', 'b']), {
      'args': {
        'ids': ['a', 'b'],
      },
    });
  });

  test('outcomes: ok, refused, failed and a relay failure', () {
    expect(sessionOutcome(const RelayOk({'ok': true, 'summary': 'marked 1'})), (
      kind: OutcomeKind.ok,
      summary: 'marked 1',
    ));
    // Over the relay a success has no `ok` (the bridge drops `ok: true`).
    expect(
      sessionOutcome(
        const RelayOk({'refused': false, 'summary': 'Turn started.'}),
      ),
      (kind: OutcomeKind.ok, summary: 'Turn started.'),
    );
    expect(
      sessionOutcome(
        const RelayOk({'ok': false, 'refused': true, 'summary': 'too new'}),
      ),
      (kind: OutcomeKind.refused, summary: 'too new'),
    );
    expect(
      sessionOutcome(
        const RelayOk({'ok': false, 'summary': 'x', 'stderr': 'boom'}),
      ),
      (kind: OutcomeKind.failed, summary: 'x\nboom'),
    );
    expect(sessionOutcome(const RelayFailed(code: 'offline', error: 'net')), (
      kind: OutcomeKind.failed,
      summary: 'offline: net',
    ));
  });
}

void _transcriptTests() {
  const id = 'aaaaaaaa-0000-4000-8000-000000000001';
  RelayOk page(
    List<Json> entries, {
    int start = 0,
    int end = 0,
    bool more = false,
    bool running = false,
  }) => RelayOk(
    pageJson(id, entries, start: start, end: end, more: more, running: running),
  );

  test('bodies of send, new and stop; queued prompts per session', () {
    expect(sendBody(id, 'hi'), {
      'args': {'id': id, 'text': 'hi'},
    });
    expect(
      sendBody(id, 'see [Image #1]', [
        {'data_b64': 'AAA'},
      ]),
      {
        'args': {
          'id': id,
          'text': 'see [Image #1]',
          'images': [
            {'data_b64': 'AAA'},
          ],
        },
      },
    );
    expect(newBody('kuhyx/demo', 'claude-sonnet-5-5', 'go'), {
      'args': {
        'repo': 'kuhyx/demo',
        'model': 'claude-sonnet-5-5',
        'text': 'go',
      },
    });
    expect(stopBody(id), {
      'args': {'id': id},
    });
    expect(
      unsentPrompts([
        {'kind': kSessionSend, 'body': sendBody(id, 'one'), 'id': 'r1'},
        {'kind': kSessionSend, 'body': sendBody('other', 'x'), 'id': 'r2'},
        {'kind': 'new_task', 'body': const {}, 'id': 'r3'},
        {'kind': kSessionSend, 'body': sendBody(id, 'two'), 'id': 'r4'},
      ], id),
      ['one', 'two'],
    );
    expect(
      sessionOutcome(const RelayOk({'queued': true})).kind,
      OutcomeKind.queued,
    );
  });

  test('newest page, older on scroll-up, then a poll of after=end while '
      'running that stops when the turn ends', () async {
    final relay = FakeRelay();
    relay.scripts['session_transcript'] = [
      page(
        [
          entryJson('prompt', text: 'p2'),
          entryJson('tool', id: 't1', name: 'Bash', text: 'ls'),
        ],
        start: 50,
        end: 90,
        more: true,
        running: true,
      ),
      page([entryJson('prompt', text: 'p1')], start: 0, end: 50),
      page(
        [
          entryJson('result', id: 't1', output: 'out'),
          entryJson('reply', text: 'r2'),
        ],
        start: 90,
        end: 120,
        running: true,
      ),
      page(const [], start: 120, end: 120),
    ];
    final feed = TranscriptFeed(
      id,
      relay.send,
      every: const Duration(milliseconds: 5),
    );
    await feed.open();
    expect(feed.entries.map((e) => e.text), ['p2', 'ls']);
    expect(feed.polling, isTrue);
    await feed.older();
    expect(feed.entries.map((e) => e.text), ['p1', 'p2', 'ls']);
    expect(feed.more, isFalse);
    await feed.older(); // nothing more: no read
    for (var i = 0; feed.running && i < 400; i++) {
      await Future<void>.delayed(const Duration(milliseconds: 5));
    }
    await Future<void>.delayed(const Duration(milliseconds: 20));
    final reads = [for (final s in relay.sent) s.$2];
    expect(reads, [
      {'id': id},
      {'id': id, 'before': 50},
      {'id': id, 'after': 90},
      {'id': id, 'after': 120},
    ]);
    expect(feed.entries.map((e) => e.text), ['p1', 'p2', 'ls', 'r2']);
    expect(feed.entries[2].output, 'out');
    expect(feed.running, isFalse);
    expect(feed.polling, isFalse);
    feed.dispose();
  });

  test('follow polls a turn that was sent; close stops every read', () async {
    final relay = FakeRelay()
      ..outcomes['session_transcript'] = page(const [], end: 10, running: true);
    relay.scripts['session_transcript'] = [page(const [], end: 10)];
    final feed = TranscriptFeed(
      id,
      relay.send,
      every: const Duration(milliseconds: 5),
    );
    await feed.open();
    expect(feed.polling, isFalse);
    feed.follow();
    await Future<void>.delayed(const Duration(milliseconds: 30));
    final polled = relay.sent.length;
    expect(polled, greaterThan(1));
    feed.close();
    await Future<void>.delayed(const Duration(milliseconds: 30));
    expect(relay.sent.length, lessThanOrEqualTo(polled + 1));
    final after = relay.sent.length;
    await Future<void>.delayed(const Duration(milliseconds: 30));
    expect(relay.sent.length, after);
    expect(feed.polling, isFalse);
    feed.dispose();
  });

  test('a refused read keeps what is loaded and names the refusal', () async {
    final relay = FakeRelay()
      ..outcomes['session_transcript'] = const RelayFailed(
        code: 'offline',
        error: 'net',
      );
    final feed = TranscriptFeed(id, relay.send);
    await feed.open();
    expect(feed.loaded, isFalse);
    expect(feed.failure?.code, 'offline');
    feed.dispose();
  });
}

class _FakeLocalCopy implements LocalCopy {
  final Map<String, Json> store = {};

  @override
  Json? snapshot(String name) => store[name];

  @override
  Future<void> saveSnapshot(String name, Json node) async => store[name] = node;

  @override
  Json? board() => null;

  @override
  Future<void> saveBoard(Json node) async {}

  @override
  Json? detail(String card) => null;

  @override
  int? stamp(String card) => null;

  @override
  Future<void> saveDetail(String card, Json data, {int? stamp}) async {}

  @override
  List<Json> outbox() => const [];

  @override
  Future<void> saveOutbox(List<Json> items) async {}

  @override
  Future<void> flush() async {}
}

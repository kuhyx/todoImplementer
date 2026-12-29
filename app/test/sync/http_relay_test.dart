import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/widgets.dart' show AppLifecycleState;
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/http_calls.dart';
import 'package:todo_implementer/sync/http_relay.dart';
import 'package:todo_implementer/sync/page_env_base.dart';
import 'package:todo_implementer/sync/services.dart';

import '../support/fakes.dart';

const _json = {'content-type': 'application/json; charset=utf-8'};

HttpRelay _relay(MockClientHandler answer) => HttpRelay(
  client: MockClient(answer),
  base: Uri.parse('http://127.0.0.1:8786/usage'),
  csrf: 'tok',
);

void main() {
  test('every routed kind makes the call the server table makes', () {
    final rows = jsonDecode(
      File('../contracts/relay-calls.json').readAsStringSync(),
    ) as List;
    expect(rows, isNotEmpty);
    for (final row in rows.cast<Json>()) {
      final call = callOf(row['kind'] as String, row['body'] as Json);
      expect(call?.method, row['method'], reason: '${row['kind']}');
      expect(call?.target, row['target'], reason: '${row['kind']}');
      expect(call?.body, row['sent'], reason: '${row['kind']}');
    }
    // The PC's own clicks: no phone relay kind, so no row in the table.
    for (final (kind, body, target) in [
      ('task_open_file', {'card': 'a'}, '/api/task/a/open-file'),
      ('task_open_folder', {'card': 'a'}, '/api/task/a/open-folder'),
      ('session_open', const <String, dynamic>{}, '/api/sessions/open'),
    ]) {
      expect(callOf(kind, body)?.target, target);
      expect(rows.any((r) => (r as Json)['kind'] == kind), isFalse);
    }
    expect(callOf('notify_test', const {}), isNull);
    expect(callOf('ask_nothing', const {'card': 'a'}), isNull);
  });

  test('a paused listener reads nothing until it is back', () async {
    var reads = 0;
    final relay = _relay((_) async {
      reads++;
      return http.Response('{"sessions":[]}', 200, headers: _json);
    });
    final sub = relay.sessions().listen((_) {});
    await pumpEventQueue();
    sub.pause();
    relay.refresh();
    await pumpEventQueue();
    expect(reads, 1);
    sub.resume();
    await pumpEventQueue();
    expect(reads, 2);
    await sub.cancel();
  });

  test(
    'a write carries the token, drops ok and reads the board again',
    () async {
      final seen = <http.Request>[];
      var n = 0;
      final relay = _relay((r) async {
        seen.add(r);
        return r.method == 'POST'
            ? http.Response(
                '{"ok":true,"task":{"id":"a"}}',
                200,
                headers: _json,
              )
            : http.Response(
                jsonEncode(boardJson([card('c${n++}')])),
                200,
                headers: _json,
              );
      });
      final ids = <String>[];
      final sub = relay.boards().listen((b) => ids.add(b.tasks.single.id));
      await pumpEventQueue();
      final out = await relay.send('task_start', {
        'card': 'a',
        'args': <String, dynamic>{},
      });
      await pumpEventQueue();
      await sub.cancel();
      expect((out as RelayOk).data, {
        'task': {'id': 'a'},
      });
      final post = seen.singleWhere((r) => r.method == 'POST');
      expect(post.url.toString(), 'http://127.0.0.1:8786/api/task/a/start');
      expect(post.headers['X-Todoimpl-Token'], 'tok');
      expect(ids, ['c0', 'c1']);
    },
  );

  test('a refusal keeps the server code and message', () async {
    final relay = _relay(
      (_) async => http.Response(
        '{"ok":false,"error":{"code":"conflict","message":"busy"}}',
        409,
        headers: _json,
      ),
    );
    final out = await relay.send('task_start', {'card': 'a'}) as RelayFailed;
    expect((out.code, out.error, out.retry), ('conflict', 'busy', true));
  });

  test('a dead server is offline until a read answers', () async {
    var up = false;
    final relay = _relay((_) async {
      if (!up) throw http.ClientException('refused');
      return http.Response('{}', 200, headers: _json);
    });
    final sub = relay.usage().listen((_) {});
    await pumpEventQueue();
    expect(relay.online.value, isFalse);
    final out = await relay.send('task_start', {'card': 'a'}) as RelayFailed;
    expect((out.code, out.retry), ('offline', true));
    up = true;
    relay.refresh();
    await pumpEventQueue();
    expect(relay.online.value, isTrue);
    await sub.cancel();
  });

  testWidgets(
    'a page out of view reads nothing, and at once when back (T2692)',
    (tester) async {
      var reads = 0;
      final relay = _relay((_) async {
        reads++;
        return http.Response('{}', 200, headers: _json);
      });
      final sub = relay.usage().listen((_) {});
      await tester.pump();
      await tester.pump(kPollSlow);
      expect(reads, 2);
      relay.hidden.value = true;
      await tester.pump(kPollSlow * 3);
      expect(reads, 2);
      relay.hidden.value = false;
      await tester.pump();
      expect(reads, 3);
      await tester.pump(kPollSlow);
      expect(reads, 4);
      unawaited(sub.cancel()); // awaited, it never ends on the fake clock
    },
  );

  testWidgets('hiding the tab hides the page the server served', (
    tester,
  ) async {
    final services = AppServices.page(
      const PageEnv(csrf: 't', build: 'b'),
      client: MockClient((_) async => http.Response('{}', 200)),
      base: Uri.parse('http://127.0.0.1:8786/'),
    );
    final relay = services.relay as HttpRelay;
    tester.binding
      ..handleAppLifecycleStateChanged(AppLifecycleState.inactive)
      ..handleAppLifecycleStateChanged(AppLifecycleState.hidden);
    expect(relay.hidden.value, isTrue);
    tester.binding
      ..handleAppLifecycleStateChanged(AppLifecycleState.inactive)
      ..handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    expect(relay.hidden.value, isFalse);
  });

  test('image_upload posts the bytes under the encoded name', () async {
    late http.Request seen;
    final relay = _relay((r) async {
      seen = r;
      return http.Response(
        '{"ok":true,"upload":{"id":"u"}}',
        200,
        headers: _json,
      );
    });
    final out = await relay.send('image_upload', {
      'name': 'ż a.pdf',
      'data_b64': base64Encode([1, 2]),
    });
    expect((out as RelayOk).data, {
      'upload': {'id': 'u'},
    });
    expect(seen.bodyBytes, [1, 2]);
    expect(seen.headers['X-Todoimpl-Name'], '%C5%BC%20a.pdf');
  });

  test('images come back as the relay sends them', () {
    http.Response img(String type) =>
        http.Response.bytes([7], 200, headers: {'content-type': type});
    expect((replyOutcome(img('image/png')) as RelayOk).data, {
      'png_b64': 'Bw==',
    });
    expect((replyOutcome(img('image/webp')) as RelayOk).data, {
      'data_b64': 'Bw==',
      'type': 'image/webp',
    });
  });

  test('the page names its shell page and its hash values', () {
    const page = PageEnv(
      csrf: 't',
      build: 'b',
      path: '/usage/',
      hash: 'task=T1',
    );
    expect(page.page, 'usage');
    expect(page.hashValue('task'), 'T1');
    expect(page.hashValue('umbrella'), isNull);
    expect(const PageEnv(csrf: 't', build: 'b').page, isNull);
  });

  testWidgets('a board read names the tag it shows and the server holds it', (
    tester,
  ) async {
    final asked = <Map<String, String>>[];
    final relay = _relay((request) async {
      asked.add(request.headers);
      const kept = {..._json, 'etag': '"a"', 'x-todoimpl-build': 'b2'};
      if (request.headers['If-None-Match'] == '"a"') {
        return http.Response('', 304, headers: kept);
      }
      return http.Response('{"build":"b2"}', 200, headers: kept);
    });
    var seen = 0;
    final sub = relay.boards().listen((_) => seen++);
    await tester.pump(kPollBoard);
    await tester.pump(kPollBoard);
    expect(seen, 1);
    expect(asked.map((h) => h['If-None-Match']), ['"0"', '"a"', '"a"']);
    expect(asked.map((h) => h['Prefer']), [
      'delta',
      'delta, wait=25',
      'delta, wait=25',
    ]);
    expect(relay.build.value, 'b2');
    unawaited(sub.cancel());
    await tester.pump(kPollBoard);
  });

  testWidgets('a held read cut by a deploy is silent, a second is not', (
    tester,
  ) async {
    var up = true;
    final relay = _relay((_) async {
      if (!up) throw http.ClientException('cut');
      return http.Response('{}', 200, headers: {..._json, 'etag': '"a"'});
    });
    final sub = relay.boards().listen((_) {});
    await tester.pump();
    up = false;
    await tester.pump(kPollBoard);
    expect(relay.online.value, isTrue);
    await tester.pump(kHeldRetry);
    expect(relay.online.value, isFalse);
    up = true;
    await tester.pump(kPollBoard);
    expect(relay.online.value, isTrue);
    unawaited(sub.cancel());
    await tester.pump(kPollBoard);
  });
}

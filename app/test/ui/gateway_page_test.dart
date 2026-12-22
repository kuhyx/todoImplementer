import 'dart:convert';
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/http_calls.dart';
import 'package:todo_implementer/ui/gateway/gateway_page.dart';

Finder _key(String k) => find.byKey(Key(k));

Finder _said(String text) =>
    find.byWidgetPredicate((w) => w is Icon && w.semanticLabel == text);

void main() {
  final sample = jsonDecode(
    File('../tests/fixtures/gateway.json').readAsStringSync(),
  ) as Json;
  final kilo = objs(sample, 'connections').first;
  final fresh = {...kilo, 'state': 'ok', 'status': 'active', 'error': ''};
  late List<HttpCall> calls;
  late List<String> opened;
  late Map<String, RelayOutcome> answers;

  Future<void> open(WidgetTester tester) async {
    calls = [];
    opened = [];
    await tester.pumpWidget(
      MaterialApp(
        home: GatewayPage(
          origin: 'http://pc',
          open: opened.add,
          ask: (call) async {
            calls.add(call);
            return answers[call.target.split('/').last]!;
          },
        ),
      ),
    );
    await tester.pump();
  }

  setUp(() => answers = {'connections': RelayOk(sample)});

  testWidgets('a typed key is saved once and the row turns ok', (tester) async {
    answers['key'] = RelayOk({'connection': fresh});
    await open(tester);
    await tester.enterText(_key('gw-key-id-kilo-gateway'), ' k1 ');
    await tester.tap(_key('gw-save-id-kilo-gateway'));
    await tester.pump();
    expect(calls.last.target, endsWith('/id-kilo-gateway/key'));
    expect(calls.last.body, {'key': 'k1'});
    expect(_said('ok (active)'), findsWidgets);
    await tester.tap(_key('gw-save-id-kilo-gateway'));
    await tester.pump();
    expect(calls, hasLength(2), reason: 'the field was cleared');
  });

  testWidgets('a refused test says why; links open', (tester) async {
    answers['test'] = const RelayFailed(code: 'internal', error: 'no luck');
    await open(tester);
    await tester.tap(_key('gw-test-id-claude'));
    await tester.pump();
    expect(_said('no luck'), findsOneWidget);
    await tester.tap(_key('gw-dashboard-id-claude'));
    await tester.tap(_key('gw-page-id-kilo-gateway'));
    expect(opened, [str(sample, 'dashboard'), str(kilo, 'keyPage')]);
  });

  testWidgets('the copied key is saved; a sentence is not', (tester) async {
    var held = 'not a key';
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      SystemChannels.platform,
      (call) async =>
          call.method == 'Clipboard.getData' ? {'text': held} : null,
    );
    answers['key'] = RelayOk({'connection': fresh});
    await open(tester);
    await tester.tap(_key('gw-paste-id-kilo-gateway'));
    await tester.pump();
    expect(calls, hasLength(1));
    expect(_key('gw-said-id-kilo-gateway'), findsOneWidget);
    held = 'k2';
    await tester.tap(_key('gw-paste-id-kilo-gateway'));
    await tester.pump();
    expect(calls.last.body, {'key': 'k2'});
  });

  testWidgets('a sign-in waits for his approval, then ends', (tester) async {
    RelayOk signin(Json more) => RelayOk({'signin': more});
    answers['signin'] = signin({
      'state': 'waiting',
      'url': 'https://kilo/ok',
      'code': 'AB',
      'expires': 1,
    });
    answers['check'] = answers['signin']!;
    await open(tester);
    await tester.tap(_key('gw-signin-id-kilo-gateway'));
    await tester.pump();
    expect(calls.last.body, {'back': 'http://pc'});
    expect(opened, ['https://kilo/ok']);
    await tester.tap(_key('gw-approve-id-kilo-gateway'));
    expect(opened, hasLength(2));
    await tester.pump(kSigninPoll);
    answers['check'] = signin({'state': 'done', 'connection': fresh});
    await tester.pump(kSigninPoll);
    await tester.pump();
    expect(_key('gw-approve-id-kilo-gateway'), findsNothing);
    expect(_said('ok (active)'), findsWidgets);

    await tester.tap(_key('gw-signin-id-kilo-gateway'));
    await tester.pump();
    answers['check'] = const RelayFailed(code: 'internal', error: 'gone');
    await tester.pump(kSigninPoll);
    await tester.pump();
    expect(_key('gw-approve-id-kilo-gateway'), findsNothing);
    answers['signin'] = signin({'state': 'denied', 'message': ''});
    await tester.tap(_key('gw-signin-id-kilo-gateway'));
    await tester.pump();
    expect(_said('denied'), findsOneWidget);
  });

  testWidgets('an unread list shows its failure', (tester) async {
    answers['connections'] = const RelayFailed(code: 'internal', error: 'down');
    await open(tester);
    expect(_key('gateway-failed'), findsOneWidget);
    answers['connections'] = RelayOk(sample);
    await tester.tap(_key('gateway-reload'));
    await tester.pump();
    expect(_key('gw-id-groq'), findsOneWidget);
  });
}

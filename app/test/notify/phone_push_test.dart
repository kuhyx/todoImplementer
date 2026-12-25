// c7a42fa0-0: the phone tells the PC where to send the pings, and a tap on
// one turns the open app to Needs you.
import 'package:design_system/design_system.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/notify/phone_push.dart';
import 'package:todo_implementer/shell/shell.dart';
import 'package:todo_implementer/ui/board/board_page.dart';

import '../support/fakes.dart';

const _channel = MethodChannel('todoimpl/push');

void main() {
  final messenger =
      TestWidgetsFlutterBinding.ensureInitialized().defaultBinaryMessenger;

  /// `MainActivity.kt` that answers `client` with [client].
  void native(Object? Function() client) => messenger
      .setMockMethodCallHandler(_channel, (call) async {
        expect(call.method, 'client');
        return client();
      });

  Future<void> fromNative(String method) => messenger.handlePlatformMessage(
    _channel.name,
    _channel.codec.encodeMethodCall(MethodCall(method)),
    (_) {},
  );

  tearDown(() => messenger.setMockMethodCallHandler(_channel, null));

  testWidgets('it asks once, registers, and again on a return or new token', (
    tester,
  ) async {
    SharedPreferences.setMockInitialValues({});
    var token = 't1';
    native(() => {'app': '1.2.0', 'build': 12, 'fcm': token});
    final put = <Json>[];
    var asked = 0;
    PhonePush push() => PhonePush(
      put: (node) async => put.add(node),
      ask: () async => asked++,
    );
    final first = push();
    await first.start();
    await first.start();
    expect(asked, 1);
    expect(put.single, {
      'platform': 'android',
      'app': '1.2.0',
      'build': 12,
      'seen': {'.sv': 'timestamp'},
      'fcm': 't1',
    });

    token = 't2';
    await fromNative('token');
    await tester.pump();
    expect(put.last['fcm'], 't2');

    final before = put.length;
    tester.binding
      ..handleAppLifecycleStateChanged(AppLifecycleState.inactive)
      ..handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pump();
    expect(put.length, before + 1);

    await push().start(); // the next start of the app
    expect(asked, 1);
  });

  testWidgets('without a token now, the one the PC knows stays', (
    tester,
  ) async {
    SharedPreferences.setMockInitialValues({'todoimpl.notify_asked': true});
    native(() => throw PlatformException(code: 'token'));
    var puts = 0;
    await PhonePush(put: (_) async => puts++, ask: () async {}).start();
    expect(puts, 0);
  });

  testWidgets('a tap turns the open app to Needs you', (tester) async {
    pixel6a(tester);
    final relay = FakeRelay();
    final tap = AttentionTap();
    await tester.pumpWidget(
      MaterialApp(
        theme: buildDarkTheme(),
        home: Shell(
          home: tap,
          board: BoardPage(relay: relay, needsYou: tap),
        ),
      ),
    );
    relay.push(
      boardJson([
        card('run', column: 'running', status: 'working'),
        card('ask', column: 'needs_you', status: 'needs_you'),
      ]),
    );
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('col-running')));
    await tester.pump();
    expect(find.byKey(const ValueKey('card-ask')), findsNothing);
    await tester.tap(find.byKey(const ValueKey('nav-usage')));
    await tester.pump();

    tap.tapped();
    await tester.pump();
    expect(find.byKey(const ValueKey('card-ask')), findsOneWidget);
  });
}

// c7a42fa0-0: the phone tells the PC where to send the pings, and a tap on
// one turns the open app to Needs you.
import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/notify/phone_push.dart';
import 'package:todo_implementer/shell/shell.dart';
import 'package:todo_implementer/ui/board/board_page.dart';
import 'package:todo_implementer/ui/board/card_sheet.dart';
import 'package:todo_implementer/ui/load_progress.dart';

import '../support/fakes.dart';

const _channel = MethodChannel('todoimpl/push');

void main() {
  final messenger =
      TestWidgetsFlutterBinding.ensureInitialized().defaultBinaryMessenger;

  /// Whether a tap on the notification started the app.
  var started = false;
  setUp(() => started = false);

  /// `MainActivity.kt` that answers `client` with [client].
  void native(Object? Function() client) => messenger
      .setMockMethodCallHandler(_channel, (call) async {
        if (call.method == 'tapped') return started;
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

  // 5810f172-0: "it is not YET visible on oard and moves to waiting column
  // after couple of seconds"; "if there is exactly one task ... take me
  // straight to that specific task".
  Future<(FakeRelay, AttentionTap, Completer<Board?>)> tapped(
    WidgetTester tester, {
    AttentionTap? tap,
  }) async {
    pixel6a(tester);
    final (relay, on) = (FakeRelay(), tap ?? AttentionTap());
    final pc = Completer<Board?>();
    relay.onFresh = () => pc.future;
    await tester.pumpWidget(
      MaterialApp(
        theme: buildDarkTheme(),
        home: Shell(
          home: on,
          board: BoardPage(relay: relay, needsYou: on),
        ),
      ),
    );
    relay.push(boardJson([card('a', column: 'running', status: 'working')]));
    await tester.pump();
    if (tap == null) on.tapped();
    await tester.pump();
    return (relay, on, pc);
  }

  Json done(String id) => card(id, column: 'needs_you', status: 'finished');

  testWidgets('a tap waits for the board of now and opens the one card', (
    tester,
  ) async {
    final (_, _, pc) = await tapped(tester);
    expect(find.byType(LoadProgress), findsOneWidget);
    pc.complete(Board.fromJson(boardJson([done('a'), card('b')])));
    await tester.pump();
    await tester.pump();
    final sheet = tester.widget<CardSheet>(find.byType(CardSheet));
    expect(sheet.card.id, 'a');
  });

  testWidgets('with two that wait it shows the column', (tester) async {
    final (_, _, pc) = await tapped(tester);
    pc.complete(Board.fromJson(boardJson([done('a'), done('b')])));
    await tester.pump();
    await tester.pump();
    expect(find.byType(CardSheet), findsNothing);
    expect(find.byKey(const ValueKey('card-a')), findsOneWidget);
    expect(find.byKey(const ValueKey('card-b')), findsOneWidget);
  });

  testWidgets('with the PC away the kept board answers', (tester) async {
    await tapped(tester);
    await tester.pump(kFreshPatience);
    await tester.pump();
    expect(find.byType(LoadProgress), findsNothing);
    expect(find.byType(CardSheet), findsNothing);
  });

  testWidgets('a tap that starts the app is answered too', (tester) async {
    SharedPreferences.setMockInitialValues({'todoimpl.notify_asked': true});
    started = true;
    native(() => null);
    final push = PhonePush(put: (_) async {}, ask: () async {});
    await push.start(); // before the board page is built
    final (_, _, pc) = await tapped(tester, tap: push.tap);
    pc.complete(Board.fromJson(boardJson([done('a')])));
    await tester.pump();
    await tester.pump();
    expect(find.byType(CardSheet), findsOneWidget);
  });
}

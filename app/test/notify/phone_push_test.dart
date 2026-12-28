// c7a42fa0-0: the phone tells the PC where to send the pings, and a tap on
// one turns the open app to Needs you.
import 'dart:async';

import 'package:crdt_sync/crdt_sync.dart'
    show FirebaseCredentials, InMemoryCredentialStore;
import 'package:design_system/design_system.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:todo_implementer/config/firebase_config.dart';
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

  /// The sign-ins app-store got, and whether it takes them.
  final logins = <Object?>[];
  Object? Function() takes = () => true;
  setUp(() {
    logins.clear();
    takes = () => true;
  });

  /// `MainActivity.kt` that answers `client` with [client].
  void native(Object? Function() client) =>
      messenger.setMockMethodCallHandler(_channel, (call) async {
        if (call.method == 'tapped') return started;
        if (call.method == 'login') {
          logins.add(call.arguments);
          return takes();
        }
        if (call.method != 'client') throw MissingPluginException();
        return client();
      });

  tearDown(() => messenger.setMockMethodCallHandler(_channel, null));

  const config = FirebaseConfig(
    apiKey: 'k',
    databaseUrl: 'https://db.test',
    syncUid: 'u',
    serverClientId: 's',
  );
  const handover = {
    'api_key': 'k',
    'database_url': 'https://db.test',
    'refresh_token': 'r1',
  };
  Future<Map<String, String>?> signedIn() async => handover;
  Json node({required bool notify}) => {
    'app': '1.2.0',
    'build': 12,
    'notify': notify,
  };

  void leaveAndReturn(WidgetTester tester) => tester.binding
    ..handleAppLifecycleStateChanged(AppLifecycleState.inactive)
    ..handleAppLifecycleStateChanged(AppLifecycleState.resumed);

  testWidgets('it asks once, registers, and again on a return', (tester) async {
    SharedPreferences.setMockInitialValues({});
    var notify = true;
    native(() => node(notify: notify));
    final put = <Json>[];
    var asked = 0;
    PhonePush push() => PhonePush(
      put: (node) async => put.add(node),
      login: signedIn,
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
      'notify': true,
    });

    notify = false; // he turned them off in the settings
    leaveAndReturn(tester);
    await tester.pump();
    expect(put, hasLength(2));
    expect(put.last['notify'], isFalse);

    await push().start(); // the next start of the app
    expect(asked, 1);
  });

  testWidgets('app-store gets the sign-in on the start and on each return', (
    tester,
  ) async {
    SharedPreferences.setMockInitialValues({'todoimpl.notify_asked': true});
    native(() => node(notify: true));
    // The links of earlier tests hear the return too: count this one's.
    final own = {...handover, 'refresh_token': 'r2'};
    await PhonePush(
      put: (_) async {},
      login: () async => own,
      ask: () async {},
    ).start();
    expect(logins, [own]);
    leaveAndReturn(tester);
    await tester.pump();
    expect(logins.where((l) => '$l' == '$own'), hasLength(2));
  });

  for (final (name, answer) in <(String, Object? Function())>[
    ('is not there', () => false),
    ('answers nothing', () => null),
    ('fails', () => throw PlatformException(code: 'login')),
  ]) {
    testWidgets('an app-store that $name leaves the app as it was', (
      tester,
    ) async {
      SharedPreferences.setMockInitialValues({'todoimpl.notify_asked': true});
      native(() => node(notify: true));
      takes = answer;
      final put = <Json>[];
      await PhonePush(
        put: (node) async => put.add(node),
        login: signedIn,
        ask: () async {},
      ).start();
      expect(logins, hasLength(1));
      expect(put, hasLength(1));
    });
  }

  testWidgets('signed out, app-store gets nothing', (tester) async {
    SharedPreferences.setMockInitialValues({'todoimpl.notify_asked': true});
    native(() => node(notify: true));
    final store = InMemoryCredentialStore();
    final push = PhonePush(
      put: (_) async {},
      login: () => wakeLogin(config, store),
      ask: () async {},
    );
    await push.start();
    expect(logins, isEmpty);

    await store.save(
      FirebaseCredentials(
        idToken: 'i',
        refreshToken: 'r1',
        expiresAt: DateTime(2027),
      ),
    );
    await push.announce();
    expect(logins, [handover]);
  });

  testWidgets('a failed read of the install keeps the node the PC has', (
    tester,
  ) async {
    SharedPreferences.setMockInitialValues({'todoimpl.notify_asked': true});
    native(() => throw PlatformException(code: 'client'));
    var puts = 0;
    await PhonePush(
      put: (_) async => puts++,
      login: signedIn,
      ask: () async {},
    ).start();
    expect(puts, 0);
    expect(logins, hasLength(1));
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
    final push = PhonePush(
      put: (_) async {},
      login: () async => null,
      ask: () async {},
    );
    await push.start(); // before the board page is built
    final (_, _, pc) = await tapped(tester, tap: push.tap);
    pc.complete(Board.fromJson(boardJson([done('a')])));
    await tester.pump();
    await tester.pump();
    expect(find.byType(CardSheet), findsOneWidget);
  });
}

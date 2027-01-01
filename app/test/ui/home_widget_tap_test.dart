// 7fedabfb-3: a tap on the home screen's widget opens the task or the tab it
// names, and the app opens again on the tab he used last.
import 'package:crdt_sync/crdt_sync.dart' show InMemoryCredentialStore;
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:rtdb_relay/rtdb_relay.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:todo_implementer/config/firebase_config.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/model/sessions.dart';
import 'package:todo_implementer/notify/phone_push.dart';
import 'package:todo_implementer/shell/app.dart';
import 'package:todo_implementer/shell/last_tab.dart';
import 'package:todo_implementer/shell/place.dart';
import 'package:todo_implementer/shell/shell.dart';
import 'package:todo_implementer/sync/home_widget.dart';
import 'package:todo_implementer/sync/layout.dart';
import 'package:todo_implementer/sync/services.dart';
import 'package:todo_implementer/ui/board/card_sheet.dart';
import 'package:todo_implementer/ui/sessions/session_sheet.dart';

import '../support/detail_harness.dart';
import '../support/fakes.dart';
import '../support/session_fakes.dart';
import '../support/usage_fakes.dart';

const _config = FirebaseConfig(
  apiKey: 'k',
  databaseUrl: 'https://db.example',
  syncUid: 'u',
  serverClientId: 'w',
);

class _Auth extends RelayAuth {
  new()
    : super(
        config: _config,
        googleToken: ({required serverClientId}) async => null,
        store: InMemoryCredentialStore(),
      );

  @override
  Future<bool> hasSession() async => true;
}

class _Gate extends E2eGate {
  new()
    : super(
        client: RtdbClient(
          layout: kTodoImplLayout,
          databaseUrl: 'https://db.example',
          idToken: () async => 't',
          httpClient: MockClient((_) async => http.Response('null', 200)),
        ),
      );

  @override
  bool get locked => false;

  @override
  Future<bool> unlock() async => true;
}

final Json _board = boardJson([
  {
    ...card('a', column: 'running'),
    'parts': [
      {'id': 'a-0', 'title': 'Build it', 'state': 'done'},
      {'id': 'a-1', 'title': 'Plug it in', 'state': 'human'},
    ],
  },
  card('b', column: 'needs_you'),
]);

const _channel = MethodChannel('todoimpl/widget');

void main() {
  late SharedPreferences prefs;
  Future<void> kept(Map<String, Object> values) async {
    SharedPreferences.setMockInitialValues(values);
    prefs = await SharedPreferences.getInstance();
  }

  setUp(() => kept({}));

  /// The app over a relay; [first] is the tap that started it.
  Future<FakeRelay> app(
    WidgetTester tester, {
    Json? first,
    PhonePush? push,
  }) async {
    pixel6a(tester);
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      _channel,
      (call) async => call.method == 'opened' ? first : null,
    );
    final relay = FakeRelay()..onFresh = () async => Board.fromJson(_board);
    await tester.pumpWidget(
      TodoImplementerApp(
        key: UniqueKey(), // each call is a new start
        nightLock: false,
        services: Future.value(
          AppServices(
            config: _config,
            auth: _Auth(),
            gate: _Gate(),
            relay: relay,
            usage: FakeUsageRelay(),
            sessions: () => Stream.value(
              SessionList.fromJson(listJson([sessionJson(id: 's')])),
            ),
            home: HomeWidget(read: () async => null),
            lastTab: LastTab(prefs),
            push: push,
          ),
        ),
      ),
    );
    await settle(tester);
    relay.push(_board);
    await settle(tester);
    return relay;
  }

  Future<void> tap(WidgetTester tester, String what, String id) async {
    await tester.binding.defaultBinaryMessenger.handlePlatformMessage(
      _channel.name,
      _channel.codec.encodeMethodCall(
        MethodCall('open', {'what': what, 'id': id}),
      ),
      (_) {},
    );
    await settle(tester);
  }

  List<String> sheets(WidgetTester tester) => [
    for (final s in tester.widgetList<CardSheet>(
      find.byType(CardSheet, skipOffstage: false),
    ))
      s.card.id,
  ];

  /// The page on screen, and the column when it is the board.
  String at(WidgetTester tester) {
    final bar = tester.widget<NavigationBar>(find.byType(NavigationBar));
    if (bar.selectedIndex != 0) return shellPages[bar.selectedIndex].key;
    return [
      for (final c in const ['backlog', 'running', 'needs_you', 'done'])
        if (tester
                .widget<IconButton>(find.byKey(ValueKey('col-$c')))
                .isSelected ??
            false)
          c,
    ].single;
  }

  testWidgets('a row opens its card, a count its column', (tester) async {
    await app(tester);
    expect(at(tester), 'needs_you');
    await tap(tester, 'card', 'a');
    expect(sheets(tester), ['a']);
    await tap(tester, 'column', 'done');
    expect(sheets(tester), isEmpty);
    expect(at(tester), 'done');

    await tester.tap(find.byKey(const ValueKey('nav-usage')));
    await settle(tester);
    await tap(tester, 'column', 'running');
    expect(at(tester), 'running');
    await tap(tester, 'column', 'running'); // the same one again
    await tap(tester, 'session', 's');
    expect(at(tester), 'sessions');
  });

  group('the first start after an update', () {
    Future<void> updated(String address, String tab) async {
      await kept({
        'todoimpl.place': '{"at": "$address", "scroll": {}}',
        'todoimpl.last_page': tab,
      });
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
          .setMockMethodCallHandler(
            const MethodChannel('todoimpl/place'),
            (call) async => call.method == 'back' ? true : null,
          );
      place = Place();
      await place.open(prefs);
    }

    tearDown(() => place = Place());

    testWidgets('opens the card that was open', (tester) async {
      await updated('/#task=a', 'board');
      await app(tester);
      expect(sheets(tester), ['a']);
      expect(at(tester), 'needs_you');
      await tester.pump(const Duration(seconds: 20));
    });

    testWidgets('opens the session that was open', (tester) async {
      await updated('/sessions#session=s', 'sessions');
      await app(tester);
      expect(at(tester), 'sessions');
      expect(find.byType(SessionSheet), findsOneWidget);
      await tester.pump(const Duration(seconds: 20));
    });

    testWidgets('a tap that starts the app wins', (tester) async {
      await updated('/#task=a', 'board');
      await app(tester, first: {'what': 'column', 'id': 'done'});
      expect(sheets(tester), isEmpty);
      expect(at(tester), 'done');
      await tester.pump(const Duration(seconds: 20));
    });
  });

  testWidgets('the tap that starts the app wins over the last tab', (
    tester,
  ) async {
    await kept({'todoimpl.last_page': 'usage'});
    await app(tester, first: {'what': 'card', 'id': 'a'});
    expect(sheets(tester), ['a']);
    await kept({'todoimpl.last_page': 'usage'});
    await app(tester, first: {'what': 'column', 'id': 'done'});
    expect(at(tester), 'done');
    await kept({'todoimpl.last_page': 'usage'});
    await app(tester, first: {'what': 'session', 'id': 's'});
    expect(at(tester), 'sessions');
  });

  testWidgets('it opens again on the tab he used last', (tester) async {
    await app(tester);
    await tester.tap(find.byKey(const ValueKey('col-running')));
    await settle(tester);
    await app(tester);
    expect(at(tester), 'running');
    await tester.tap(find.byKey(const ValueKey('nav-usage')));
    await settle(tester);
    final relay = await app(tester);
    expect(at(tester), 'usage');
    await tester.tap(find.byKey(const ValueKey('nav-board')));
    await settle(tester);
    relay.push(_board); // the fake keeps none for a page that opens late
    await settle(tester);
    expect(at(tester), 'running', reason: 'the column is kept with it');
  });

  testWidgets('a tap on the notification wins over the last tab', (
    tester,
  ) async {
    await kept({
      'todoimpl.last_page': 'usage',
      'todoimpl.last_column': 'done',
      'todoimpl.notify_asked': true,
    });
    const push = MethodChannel('todoimpl/push');
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      push,
      (call) async => call.method == 'tapped' ? true : null,
    );
    addTearDown(
      () => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
        push,
        null,
      ),
    );
    await app(
      tester,
      push: PhonePush(put: (_) async {}, login: () async => null),
    );
    expect(sheets(tester), ['b'], reason: 'the one card that waits');
  });
}

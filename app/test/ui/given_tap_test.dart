// 1374020a-0: a tap on one of the board's tasks in his Tasks app opens its
// card, also when the tap starts the app and when another sheet is open.
import 'package:crdt_sync/crdt_sync.dart' show InMemoryCredentialStore;
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:rtdb_relay/rtdb_relay.dart';
import 'package:todo_implementer/config/firebase_config.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/shell/app.dart';
import 'package:todo_implementer/sync/given_tasks.dart';
import 'package:todo_implementer/sync/layout.dart';
import 'package:todo_implementer/sync/services.dart';
import 'package:todo_implementer/ui/board/card_sheet.dart';

import '../support/detail_harness.dart';
import '../support/fakes.dart';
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

void main() {
  /// The app over a relay; [first] is the tap that started it.
  Future<(FakeRelay, void Function(String))> app(
    WidgetTester tester, {
    String? first,
  }) async {
    pixel6a(tester);
    late void Function(String) tap;
    final relay = FakeRelay();
    await tester.pumpWidget(
      TodoImplementerApp(
        nightLock: false,
        services: Future.value(
          AppServices(
            config: _config,
            auth: _Auth(),
            gate: _Gate(),
            relay: relay,
            usage: FakeUsageRelay(),
            given: GivenTasks(
              give: (_) async {},
              listen: (open) async {
                tap = open;
                if (first != null) open(first);
              },
            ),
          ),
        ),
      ),
    );
    await settle(tester);
    relay.push(_board);
    await settle(tester);
    return (relay, tap);
  }

  List<String> sheets(WidgetTester tester) => [
    for (final s in tester.widgetList<CardSheet>(
      find.byType(CardSheet, skipOffstage: false),
    ))
      s.card.id,
  ];

  testWidgets('a part that started the app opens its card', (tester) async {
    await app(tester, first: 'a-1');
    expect(sheets(tester), ['a']);
  });

  testWidgets('a tap replaces the open sheet, from any tab', (tester) async {
    final (_, tap) = await app(tester);
    expect(sheets(tester), isEmpty);
    tap('b');
    await settle(tester);
    expect(sheets(tester), ['b']);
    tap('a-1');
    await settle(tester);
    expect(sheets(tester), ['a']);

    Navigator.of(tester.element(find.byType(CardSheet))).pop();
    await settle(tester);
    await tester.tap(find.byIcon(Icons.insights_outlined).last);
    await settle(tester);
    tap('b');
    await settle(tester);
    expect(sheets(tester), ['b']);
  });
}

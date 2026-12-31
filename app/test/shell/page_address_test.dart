import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/shell/app.dart';
import 'package:todo_implementer/sync/page_address.dart';
import 'package:todo_implementer/sync/page_env_base.dart';
import 'package:todo_implementer/sync/services.dart';
import 'package:todo_implementer/ui/board/card_sheet.dart';
import 'package:todo_implementer/ui/gateway/gateway_page.dart';
import 'package:todo_implementer/ui/issues/issues_page.dart';
import 'package:todo_implementer/ui/sessions/session_sheet.dart';
import 'package:todo_implementer/ui/track/track_page.dart';

import '../support/fake_bar.dart';
import '../support/fakes.dart';

const _json = {'content-type': 'application/json; charset=utf-8'};
const _sid = '11111111-2222-3333-4444-555555555555';

Future<void> _settle(WidgetTester tester) async {
  for (var i = 0; i < 6; i++) {
    await tester.pump(const Duration(milliseconds: 200));
  }
}

/// The PC page as the browser opens it at [bar]'s address.
Future<void> _open(WidgetTester tester, FakeBar bar) async {
  await tester.pumpWidget(
    TodoImplementerApp(
      nightLock: false,
      address: PageAddress(bar),
      services: Future.value(
        AppServices.page(
          const PageEnv(csrf: 't', build: 'b1').at(bar.current),
          client: MockClient(
            (r) async => http.Response(
              jsonEncode(switch (r.url.path) {
                '/api/board' => boardJson([card('c1'), card('c2')]),
                '/api/sessions' => {
                  'sessions': [
                    {'id': _sid, 'title': 'Own session', 'state': 'idle'},
                  ],
                },
                _ => <String, dynamic>{},
              }),
              200,
              headers: _json,
            ),
          ),
          base: Uri.parse('http://127.0.0.1:8786/'),
        ),
      ),
    ),
  );
  await _settle(tester);
  addTearDown(() async {
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 20));
  });
}

String? _sheet(WidgetTester tester) => tester
    .widgetList<CardSheet>(find.byType(CardSheet))
    .map((s) => s.card.id)
    .singleOrNull;

Future<void> _tapCard(WidgetTester tester, String id) async {
  await tester.tap(find.text('Title $id'));
  await _settle(tester);
}

Future<void> _close(WidgetTester tester) async {
  tester.state<NavigatorState>(find.byType(Navigator).first).pop();
  await _settle(tester);
}

void main() {
  testWidgets('an open card is in the address; Back closes it, Forward '
      'opens it again', (tester) async {
    final bar = FakeBar();
    await _open(tester, bar);
    await _tapCard(tester, 'c1');
    expect(bar.current, '/#task=c1');
    bar.back();
    await _settle(tester);
    expect(_sheet(tester), isNull);
    expect(bar.current, '/');
    bar.forward();
    await _settle(tester);
    expect(_sheet(tester), 'c1');
    expect(bar.entries, ['/', '/#task=c1']);
  });

  testWidgets('closing a card takes it out of the address, and card after '
      'card does not pile up', (tester) async {
    final bar = FakeBar();
    await _open(tester, bar);
    await _tapCard(tester, 'c1');
    await _close(tester);
    expect(bar.current, '/');
    await _tapCard(tester, 'c2');
    expect(bar.entries, ['/', '/#task=c2']);
    bar.back();
    await _settle(tester);
    expect(_sheet(tester), isNull);
  });

  testWidgets('a link opens its card and stays as it is; the next card is '
      'one Back away', (tester) async {
    final bar = FakeBar('/#task=c2');
    await _open(tester, bar);
    expect(_sheet(tester), 'c2');
    expect(bar.entries, ['/#task=c2']);
    await _close(tester);
    await _tapCard(tester, 'c1');
    expect(bar.entries, ['/', '/#task=c1']);
  });

  testWidgets('an address typed by hand opens its card, one that names it '
      'loosely is set right', (tester) async {
    final bar = FakeBar();
    await _open(tester, bar);
    await _tapCard(tester, 'c1');
    bar.type('/#task=c2&x=1');
    await _settle(tester);
    expect(_sheet(tester), 'c2');
    expect(bar.entries, ['/', '/#task=c1', '/#task=c2']);
  });

  testWidgets('a card the board does not have is said in words', (
    tester,
  ) async {
    await _open(tester, FakeBar('/#task=gone'));
    expect(_sheet(tester), isNull);
    expect(find.text('missing gone'), findsOneWidget);
  });

  testWidgets('a tab is in the address and Back returns to the one before', (
    tester,
  ) async {
    final bar = FakeBar();
    await _open(tester, bar);
    await tester.tap(find.byKey(const ValueKey('nav-usage')));
    await _settle(tester);
    expect(bar.current, '/usage');
    bar.back();
    await _settle(tester);
    final nav = tester.widget<NavigationBar>(find.byType(NavigationBar));
    expect(nav.selectedIndex, 0);
    expect(bar.entries, ['/', '/usage']);
  });

  testWidgets('a session sheet has its address, also as a link', (
    tester,
  ) async {
    final bar = FakeBar('/sessions#session=$_sid');
    await _open(tester, bar);
    expect(find.byType(SessionSheet), findsOneWidget);
    await _close(tester);
    expect(bar.current, '/sessions');
    await tester.tap(find.byKey(const ValueKey('nav-board')));
    await _settle(tester);
    bar.type('/sessions#session=$_sid');
    await _settle(tester);
    expect(find.byType(SessionSheet), findsOneWidget);
  });

  testWidgets('the pages over the shell come and go with the address', (
    tester,
  ) async {
    final bar = FakeBar();
    await _open(tester, bar);
    await tester.tap(find.byKey(const Key('status')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('gateway')));
    await _settle(tester);
    expect(bar.current, '/gateway');
    for (final (address, page) in [
      ('/issues#task=c1', IssuesPage),
      ('/#umbrella=c1', TrackPage),
      ('/gateway', GatewayPage),
    ]) {
      bar.type(address);
      await _settle(tester);
      expect(find.byType(page), findsOneWidget);
      expect(bar.current, address);
    }
    bar.type('/');
    await _settle(tester);
    expect(find.byType(GatewayPage), findsNothing);
  });
}

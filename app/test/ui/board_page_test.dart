import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/board/board_header.dart';
import 'package:todo_implementer/ui/board/board_page.dart';
import 'package:todo_implementer/ui/load_progress.dart';

import '../support/fakes.dart';

Json _many(int n) => boardJson([
  for (var i = 0; i < n; i++) card('b$i', updated: i),
  card(
    'n1',
    column: 'needs_you',
    status: 'needs_you',
    needs: {
      'kind': 'claude_question',
      'text': 'answer it',
      'category': 'questions',
      'effort': 1,
    },
    route: 'credits',
    cost: 1.5,
    tiers: true,
    repo: null,
  ),
  card('r1', column: 'running', status: 'working', repo: 'kuhyx/other'),
]);

Future<FakeRelay> _pump(WidgetTester tester, {double keyboard = 0}) async {
  pixel6a(tester, keyboard: keyboard);
  final relay = FakeRelay();
  await tester.pumpWidget(
    MaterialApp(
      theme: buildDarkTheme(),
      home: Scaffold(
        body: SafeArea(child: BoardPage(relay: relay)),
      ),
    ),
  );
  return relay;
}

Future<FakeRelay> _window(WidgetTester tester, Size size) async {
  tester.view
    ..physicalSize = size
    ..devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final relay = FakeRelay();
  await tester.pumpWidget(
    MaterialApp(
      theme: buildDarkTheme(),
      home: Scaffold(body: BoardPage(relay: relay)),
    ),
  );
  return relay;
}

void main() {
  for (final width in [900.0, 1280.0, 1600.0]) {
    testWidgets('what the Activity app suggested has a bulb and a filter', (
      tester,
    ) async {
      final relay = await _pump(tester);
      relay.push(boardJson([card('own'), card('idea', suggested: true)]));
      await tester.pumpAndSettle();
      final bulb = find.byIcon(Icons.lightbulb_outline);
      expect(
        find.descendant(
          of: find.byKey(const ValueKey('card-idea')),
          matching: bulb,
        ),
        findsOneWidget,
      );
      expect(bulb, findsOneWidget);
      await tester.tap(find.byKey(const Key('repo')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Suggested'));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('card-own')), findsNothing);
      expect(find.byKey(const ValueKey('card-idea')), findsOneWidget);
    });

    testWidgets('every column stands beside the others at $width px', (
      tester,
    ) async {
      final relay = await _window(tester, Size(width, 900));
      relay.push(_many(5));
      await tester.pump();
      for (final id in ['b0', 'b1', 'b2', 'b3', 'b4', 'n1', 'r1']) {
        expect(find.byKey(ValueKey('card-$id')), findsOneWidget);
      }
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('a column with no cards is a strip until a card arrives', (
    tester,
  ) async {
    final relay = await _window(tester, const Size(1280, 900));
    double wide(String id) => tester.getSize(find.byKey(ValueKey(id))).width;
    Json now({required bool waits}) => boardJson([
      for (var i = 0; i < 9; i++) card('b$i'),
      card('r1', column: 'running', status: 'working'),
      if (waits) card('n1', column: 'needs_you', status: 'needs_you'),
    ]);
    relay.push(now(waits: false));
    await tester.pumpAndSettle();
    for (final id in ['needs_you', 'done']) {
      expect(wide('side-$id'), kStrip);
      final strip = find.byKey(ValueKey('strip-$id'));
      expect(
        find.descendant(of: strip, matching: find.text('0')),
        findsOneWidget,
      );
      // its head stands over it
      expect(
        tester.getTopLeft(strip).dx,
        tester.getTopLeft(find.byKey(ValueKey('side-$id'))).dx,
      );
    }
    final free = wide('side-backlog');
    expect(free, wide('side-running'));
    expect(free, greaterThan(1280 / 4));
    expect(find.byKey(const Key('empty-column')), findsNothing);

    relay.push(now(waits: true));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('strip-needs_you')), findsNothing);
    expect(wide('side-needs_you'), wide('side-backlog'));
    expect(find.byKey(const ValueKey('card-n1')), findsOneWidget);
    expect(tester.takeException(), isNull);

    relay.push(boardJson([]));
    await tester.pumpAndSettle();
    expect(find.text('Empty'), findsNWidgets(4)); // one under each name
    expect(tester.takeException(), isNull);
  });

  for (final size in const [Size(899, 900), Size(412, 700)]) {
    testWidgets('below 900 px what waits stands above what runs ($size)', (
      tester,
    ) async {
      final relay = await _window(tester, size);
      Json runs(int n, {bool waits = true}) => boardJson([
        for (var i = 0; i < n; i++)
          card('r$i', column: 'running', status: 'working', updated: n - i),
        if (waits) card('n1', column: 'needs_you', status: 'needs_you'),
      ]);
      relay.push(runs(60, waits: false));
      await tester.pump();
      await tester.tap(find.byKey(const ValueKey('col-running')));
      await tester.pumpAndSettle();
      final first = find.byKey(const ValueKey('card-r0'));
      expect(first, findsOneWidget);
      await tester.fling(first, const Offset(-300, 0), 2000);
      await tester.pumpAndSettle();
      expect(first, findsNothing);

      // It starts to wait while he is on the second page: he stays there.
      relay.push(runs(60));
      await tester.pumpAndSettle();
      final waits = find.byKey(const ValueKey('card-n1'));
      expect(waits, findsOneWidget);
      expect(first, findsNothing);
      final running = find.byKey(const ValueKey('grid-running-effort'));
      expect(
        tester.getBottomLeft(waits).dy,
        lessThan(tester.getTopLeft(running).dy),
      );
      expectNoVerticalScroll(tester);

      relay.push(runs(0));
      await tester.pumpAndSettle();
      expect(waits, findsOneWidget);
      expect(find.byKey(const Key('empty-column')), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('a running tile stays in its place and says its task', (
    tester,
  ) async {
    final now = DateTime.now().millisecondsSinceEpoch ~/ 1000;
    Json runs(String id, double started, int ago, {String title = 'demo'}) => {
      ...card(
        id,
        column: 'running',
        status: 'working',
        title: title,
        updated: now - ago,
      ),
      'started': started,
      'parts': [
        for (final (state, name) in [('todo', 'Later'), ('working', 'Now')])
          {'id': '$id-$state', 'title': '$name $id', 'state': state},
      ],
    };
    final relay = await _window(tester, const Size(1280, 900));
    // the reading order: row by row, then from the left
    double place(String id) {
      final at = tester.getTopLeft(find.byKey(ValueKey(id)));
      return at.dy * 10000 + at.dx;
    }

    for (final (a, b) in [(200, 7300), (7300, 200)]) {
      relay.push(
        boardJson([
          runs('new', 30, a),
          runs('old', 10.5, b),
          runs('mid', 20, 5, title: 'Own title'),
        ]),
      );
      await tester.pump();
      expect(place('card-old'), lessThan(place('card-mid')));
      expect(place('card-mid'), lessThan(place('card-new')));
    }
    Finder within(String id, String text) => find.descendant(
      of: find.byKey(ValueKey('card-$id')),
      matching: find.text(text),
    );
    expect(within('new', '2 tasks: Now new'), findsOneWidget);
    expect(within('new', '2h'), findsOneWidget);
    expect(within('old', '3m'), findsOneWidget);
    expect(within('mid', 'demo'), findsOneWidget); // its repo, said once
    expect(within('mid', '2 tasks: Now mid'), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('waits for the PC with a loader', (tester) async {
    await _pump(tester);
    expect(find.byType(LoadProgress), findsOneWidget);
  });

  for (final keyboard in [0.0, 300.0]) {
    testWidgets('fits one Pixel 6a screen, pages sideways (kb $keyboard)', (
      tester,
    ) async {
      final relay = await _pump(tester, keyboard: keyboard);
      relay.push(_many(30));
      await tester.pumpAndSettle();
      // Needs you has cards, so it opens first.
      expect(find.byKey(const ValueKey('card-n1')), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('col-backlog')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('card-b29')), findsOneWidget);
      expectNoVerticalScroll(tester);
      expect(find.byType(PageView), findsOneWidget);
    });
  }

  testWidgets('search, repo filter, sort and an empty column', (tester) async {
    final relay = await _pump(tester);
    relay.push(_many(3));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('col-done')));
    await tester.pumpAndSettle();
    expect(find.text('Empty'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('col-backlog')));
    await tester.enterText(find.byKey(const Key('search')), 'b2');
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('card-b1')), findsNothing);
    expect(find.byKey(const ValueKey('card-b2')), findsOneWidget);
    await tester.enterText(find.byKey(const Key('search')), '');
    await tester.tap(find.byKey(const Key('repo')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('other').last);
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('card-b1')), findsNothing);
    await tester.tap(find.byKey(const Key('repo')));
    await tester.pumpAndSettle();
    await tester.tap(find.byIcon(Icons.person_outline));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('repo')));
    await tester.pumpAndSettle();
    await tester.tap(find.byIcon(Icons.select_all));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('sort')));
    await tester.pumpAndSettle();
    for (final word in ['Effort', 'Priority', 'Updated', 'Cost', 'Title']) {
      expect(find.text(word), findsOneWidget, reason: word);
    }
    await tester.tap(find.byIcon(Icons.attach_money).last);
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('card-b1')), findsOneWidget);
  });

  testWidgets('credits switch, refresh and copy-errors', (tester) async {
    final relay = await _pump(tester);
    relay
      ..push(
        boardJson(
          [card('a')],
          extra: {
            'error': {'code': 'internal', 'message': 'stale'},
            'alert': {'kind': 'overage', 'text': 'over', 'until': 9},
            'api_key': {
              'state': 'invalid',
              'level': 'error',
              'text': 'bad',
              'expires': null,
            },
            'limit': {
              'active': true,
              'until': 5,
              'credits': {'enabled': true, 'state': 'ready', 'text': 't'},
            },
          },
        ),
      )
      ..outcomes['snapshot_refresh'] = const RelayFailed(
        code: 'offline',
        error: 'no net',
      );
    await tester.pumpAndSettle();
    // a phone has the strip behind the status button, red for this board
    expect(find.byIcon(Icons.key_off), findsNothing);
    expect(
      tester.widget<Icon>(find.byIcon(Icons.memory)).color,
      AppPalette.danger,
    );
    await tester.tap(find.byKey(const Key('status')));
    await tester.pumpAndSettle();
    expect(find.byIcon(Icons.key_off), findsOneWidget);
    await tester.tap(find.byKey(const Key('credits')));
    await tester.tap(find.byKey(const Key('refresh')));
    await tester.pumpAndSettle();
    expect(relay.sent.map((s) => s.$1), [
      'credits_fallback',
      'snapshot_refresh',
    ]);
    expect(relay.sent.first.$2, {
      'args': {'enabled': false},
    });
    expect(find.byKey(const Key('board-failure')), findsOneWidget);
    String? copied;
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      SystemChannels.platform,
      (call) async {
        if (call.method == 'Clipboard.setData') {
          copied = (call.arguments as Map)['text'] as String;
        }
        return null;
      },
    );
    await tester.tap(find.byKey(const Key('copy-errors')));
    await tester.pumpAndSettle();
    expect(copied, 'offline: no net');
  });

  testWidgets('a key warning is amber', (tester) async {
    final relay = await _pump(tester);
    relay.push(
      boardJson(
        [card('a')],
        extra: {
          'api_key': {
            'state': 'expiring',
            'level': 'warn',
            'text': 'soon',
            'expires': null,
          },
        },
      ),
    );
    await tester.pumpAndSettle();
    expect(
      tester.widget<Icon>(find.byIcon(Icons.memory)).color,
      AppPalette.warning,
    );
    await tester.tap(find.byKey(const Key('status')));
    await tester.pumpAndSettle();
    final icon = tester.widget<Icon>(find.byIcon(Icons.key_off));
    expect(icon.color, AppPalette.warning);
  });
}

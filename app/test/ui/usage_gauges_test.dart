// T2348: the piggy beside the credits switch said nothing, and the plan
// usage limit was not on the board at all.
import 'package:design_system/design_system.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/board/board_header.dart';
import 'package:todo_implementer/ui/board/usage_week.dart';

import '../support/fakes.dart';

Json _credits({
  bool enabled = true,
  bool over = false,
  String state = 'ready',
}) => {
  'enabled': enabled,
  'state': state,
  'text': 't',
  'cap_usd': 95.0,
  'spent_period_usd': over ? 95.26 : 23.75,
  'remaining_usd': 94.7,
  'over_cap': over,
};

Board _board({Json credits = const {}, bool active = false}) => Board.fromJson(
  boardJson(
    const [],
    extra: {
      'limit': {
        'active': active,
        'until': active ? 1795165200 : null,
        'credits': credits.isEmpty ? _credits() : credits,
      },
    },
  ),
);

const Json _usage = {
  'five_hour': {
    'utilization': 0.12,
    'resets_at': 1795160000,
    'status': 'allowed',
  },
  'seven_day': {
    'utilization': 0.93,
    'resets_at': 1795165199,
    'status': 'allowed',
  },
};

Future<void> _pump(
  WidgetTester tester,
  Board board, {
  Json? usage,
  ReadPlanWeeks? planWeeks,
}) async {
  pixel6a(tester);
  await tester.pumpWidget(
    MaterialApp(
      theme: buildDarkTheme(),
      home: Scaffold(
        body: StatusStrip(
          board: board,
          usage: usage,
          planWeeks: planWeeks,
          errors: 0,
          onCredits: (_) {},
          onOverride: (_, _, _) {},
          onRefresh: () {},
          onCopyErrors: () {},
        ),
      ),
    ),
  );
}

/// The colour of a gauge's glyph, which says how full it is.
Color? _color(WidgetTester tester, String key) => tester
    .widget<Icon>(
      find.descendant(of: find.byKey(Key(key)), matching: find.byType(Icon)),
    )
    .color;

AppProgress _bar(WidgetTester tester, String key) => tester.widget<AppProgress>(
  find.descendant(of: find.byKey(Key(key)), matching: find.byType(AppProgress)),
);

void main() {
  testWidgets(
    '[T2348] the piggy is gone; two rings show plan and credits use',
    (tester) async {
      await _pump(tester, _board(), usage: _usage);
      expect(find.byIcon(Icons.savings_outlined), findsNothing);
      final plan = _bar(tester, 'gauge-plan');
      expect(plan.value, closeTo(0.93, 1e-9)); // the fuller window wins
      expect(_color(tester, 'gauge-plan'), AppPalette.warning);
      final credits = _bar(tester, 'gauge-credits');
      expect(credits.value, closeTo(0.25, 1e-9));
      expect(_color(tester, 'gauge-credits'), AppPalette.accent);
    },
  );

  testWidgets('a tap shows the numbers and the resets', (tester) async {
    await _pump(tester, _board(active: true), usage: _usage);
    await tester.tap(find.byKey(const Key('gauge-plan')));
    await tester.pumpAndSettle();
    expect(find.text('12%'), findsOneWidget);
    expect(find.text('93%'), findsOneWidget);
    expect(find.text(r'$23.75 / $95.00'), findsOneWidget);
    expect(find.byKey(const Key('gauge-limit-until')), findsOneWidget);
  });

  testWidgets('21b9c44a the week is a graph with the reset as a drop', (
    tester,
  ) async {
    const end = 1798189200.0; // Fri 25 Dec 2026, 10:00
    const day = 86400.0;
    const week = {
      'generated_at': end - day,
      'five_hour': null,
      'seven_day': {'utilization': 0.5, 'resets_at': end, 'status': 'allowed'},
      'week_history': [
        {'at': end - 7 * day, 'used': 0.0},
        {'at': end - 6 * day, 'used': 0.96, 'estimated': true},
        {'at': end - 3 * day, 'used': 0.0},
        {'at': end - 2 * day, 'used': 0.5},
      ],
    };
    await _pump(tester, _board(), usage: week);
    await tester.tap(find.byKey(const Key('gauge-plan')));
    await tester.pumpAndSettle();
    final graph = find.byKey(const Key('usage-week'));
    final size = tester.getSize(graph);
    // A point of the plot: days into the week, and the share of the limit.
    Offset at(double days, double used) => Offset(
      36 + days / 7 * (size.width - 36),
      size.height - 16 - used * (size.height - 22),
    );
    expect(
      graph,
      paints..path(
        includes: [at(2, 0.9), at(3.9, 0.9), at(5.5, 0.4)],
        excludes: [at(0.5, 0.1), at(4.1, 0.1), at(5.5, 0.6), at(6.5, 0.1)],
      ),
    );
    expect(tester.takeException(), isNull);
  });

  testWidgets('the forecast is a dashed line up to the limit, in its range', (
    tester,
  ) async {
    const end = 1798189200.0;
    const day = 86400.0;
    Json point(double days, double used, double low, double high) => {
      'at': end - 7 * day + days * day,
      'used': used,
      'low': low,
      'high': high,
    };
    await _pump(
      tester,
      _board(),
      usage: {
        'generated_at': end - 3 * day,
        'five_hour': null,
        'seven_day': {
          'utilization': 0.5,
          'resets_at': end,
          'status': 'allowed',
        },
        'week_history': [
          {'at': end - 7 * day, 'used': 0.0},
          {'at': end - 4 * day, 'used': 0.5},
        ],
        'week_forecast': {
          'points': [
            point(4, 0.5, 0.5, 0.5),
            point(6, 1, 0.8, 1),
            point(7, 1, 0.9, 1),
          ],
          'busy': 2,
          'hits_at': end - day,
          'hits_early': end - 1.5 * day,
          'hits_late': null,
        },
      },
    );
    await tester.tap(find.byKey(const Key('gauge-plan')));
    await tester.pumpAndSettle();
    final graph = find.byKey(const Key('usage-week'));
    final size = tester.getSize(graph);
    Offset at(double days, double used) => Offset(
      36 + days / 7 * (size.width - 36),
      size.height - 16 - used * (size.height - 22),
    );
    expect(
      graph,
      paints
        ..path(includes: [at(5.9, 0.9)], excludes: [at(5.9, 0.5), at(3, 0.4)])
        ..circle(x: at(6, 1).dx, y: at(6, 1).dy, color: AppPalette.danger),
    );
    expect(tester.takeException(), isNull);
  });

  testWidgets('older weeks: a step back, all at once, and a retry', (
    tester,
  ) async {
    const end = 1798189200.0;
    const day = 86400;
    const minute = end ~/ 60;
    var asked = 0;
    await _pump(
      tester,
      _board(),
      usage: {
        'generated_at': end - day,
        'five_hour': null,
        'seven_day': {
          'utilization': 0.2,
          'resets_at': end,
          'status': 'allowed',
        },
        'week_history': [
          {'at': end - 7 * day, 'used': 0.2},
        ],
      },
      planWeeks: () async => ++asked == 1
          ? const RelayFailed(code: 'offline', error: 'PC off', retry: true)
          : const RelayOk({
              // Three weeks: 40 % (worked out), 100 %, then this one.
              'minutes': [minute - 21 * 1440, 7 * 1440, 7 * 1440],
              'percent': [40, 100, 20],
              'estimated': [1, 0, 0],
            }),
    );
    await tester.tap(find.byKey(const Key('gauge-plan')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('usage-week-retry')));
    await tester.pumpAndSettle();
    final graph = find.byKey(const Key('usage-week'));
    final size = tester.getSize(graph);
    Offset at(double part, double used) => Offset(
      36 + part * (size.width - 36),
      size.height - 16 - used * (size.height - 22),
    );
    expect(
      graph,
      paints..path(includes: [at(0.5, 0.1)], excludes: [at(0.5, 0.3)]),
    );
    IconButton button(String name) =>
        tester.widget(find.byKey(Key('usage-week-$name')));
    expect(button('after').onPressed, isNull);
    await tester.tap(find.byKey(const Key('usage-week-before')));
    await tester.pump();
    expect(graph, paints..path(includes: [at(0.5, 0.9)]));
    await tester.tap(find.byKey(const Key('usage-week-before')));
    await tester.pump();
    expect(
      graph,
      paints..path(includes: [at(0.5, 0.3)], excludes: [at(0.5, 0.5)]),
    );
    expect(button('before').onPressed, isNull);
    await tester.tap(find.byKey(const Key('usage-week-whole')));
    await tester.pump();
    expect(
      graph,
      paints..path(
        includes: [at(0.2, 0.3), at(0.5, 0.9), at(0.8, 0.1)],
        excludes: [at(0.2, 0.5), at(0.8, 0.3)],
      ),
    );
    expect(tester.takeException(), isNull);
  });

  testWidgets('no history is no graph', (tester) async {
    await _pump(tester, _board(), usage: _usage);
    await tester.tap(find.byKey(const Key('gauge-plan')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('usage-week')), findsNothing);
  });

  testWidgets('credits at the cap are red; switched off they dim', (
    tester,
  ) async {
    await _pump(tester, _board(credits: _credits(over: true)));
    expect(_bar(tester, 'gauge-credits').value, 1.0);
    expect(_color(tester, 'gauge-credits'), AppPalette.danger);
    expect(_bar(tester, 'gauge-plan').value, 0.0); // no usage read yet
    await _pump(tester, _board(credits: _credits(enabled: false)));
    final dim = tester.widget<Opacity>(
      find.descendant(
        of: find.byKey(const Key('gauge-credits')),
        matching: find.byType(Opacity),
      ),
    );
    expect(dim.opacity, lessThan(1));
  });

  testWidgets('a plan at its limit is red', (tester) async {
    await _pump(
      tester,
      _board(),
      usage: const {
        'five_hour': {'utilization': 1.0, 'resets_at': 1, 'status': 'rejected'},
        'seven_day': null,
      },
    );
    expect(_color(tester, 'gauge-plan'), AppPalette.danger);
  });
}

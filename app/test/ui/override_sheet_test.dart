import 'package:design_system/design_system.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/http_calls.dart';
import 'package:todo_implementer/ui/board/board_page.dart';

import '../support/fakes.dart';

const _picks = {
  'models': [
    {'id': 'claude-fable-5-2', 'label': 'Fable 5.2'},
    {'id': 'claude-opus-5-6', 'label': 'Opus 5.6', 'effort': 'max'},
  ],
  'efforts': [
    {'id': 'low', 'label': 'low'},
    {'id': 'max', 'label': 'max'},
  ],
};

/// The board as the phone reads it: RTDB keeps no null.
Future<FakeRelay> _pump(WidgetTester tester, {Json? now}) async {
  pixel6a(tester);
  final relay = FakeRelay();
  await tester.pumpWidget(
    MaterialApp(
      theme: buildDarkTheme(),
      home: Scaffold(
        body: SafeArea(child: BoardPage(relay: relay)),
      ),
    ),
  );
  relay.push(
    boardJson(
      [card('a')],
      extra: {
        if (now != null) 'run_override': {..._picks, ...now},
      },
    ),
  );
  await tester.pumpAndSettle();
  await _tap(tester, 'status'); // a phone's strip is behind it
  return relay;
}

Future<void> _tap(WidgetTester tester, String key) async {
  final found = find.byWidgetPredicate(
    (w) => w.key == Key(key) || w.key == ValueKey(key),
  );
  await tester.tap(found);
  await tester.pumpAndSettle();
}

bool? _on(WidgetTester tester) =>
    tester.widget<IconButton>(find.byKey(const Key('override'))).isSelected;

void main() {
  testWidgets('a board that predates it has no button', (tester) async {
    await _pump(tester);
    expect(find.byKey(const Key('override')), findsNothing);
  });

  testWidgets('a model, a level and a time go out together on the check', (
    tester,
  ) async {
    final relay = await _pump(tester, now: {});
    expect(_on(tester), isFalse);
    await _tap(tester, 'override');
    expect(tester.takeException(), isNull);
    FilledButton apply() =>
        tester.widget(find.byKey(const Key('override-apply')));
    expect(apply().onPressed, isNull); // nothing to change yet
    expect(find.byKey(const Key('override-off')), findsNothing);
    await _tap(tester, 'override-model-claude-opus-5-6');
    await _tap(tester, 'override-effort-max');
    await _tap(tester, 'override-hours-24');
    expect(relay.sent, isEmpty);
    await _tap(tester, 'override-apply');
    expect(relay.sent.single.$1, 'run_override');
    expect(relay.sent.single.$2, {
      'args': {'model': 'claude-opus-5-6', 'effort': 'max', 'hours': 24},
    });
    expect(find.byKey(const Key('override-apply')), findsNothing); // closed
    final call = callOf(relay.sent.single.$1, relay.sent.single.$2);
    expect(call?.target, '/api/settings/run-override');
  });

  testWidgets('the usual chips name what usual is; the level follows the '
      'model', (tester) async {
    await _pump(
      tester,
      now: {
        'usual': {'model': 'Sonnet 5.6', 'effort': 'medium'},
      },
    );
    await _tap(tester, 'override');
    Finder on(String half, String text) => find.descendant(
      of: find.byKey(ValueKey('override-$half-default')),
      matching: find.text(text),
    );
    expect(on('model', 'Sonnet 5.6'), findsOneWidget);
    expect(on('effort', 'medium'), findsOneWidget);
    await _tap(tester, 'override-model-claude-opus-5-6');
    expect(on('effort', 'max'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('no end leaves the hours out; the other half stays as usual', (
    tester,
  ) async {
    final relay = await _pump(tester, now: {});
    await _tap(tester, 'override');
    await _tap(tester, 'override-effort-low');
    await _tap(tester, 'override-hours-none');
    await _tap(tester, 'override-apply');
    expect(relay.sent.single.$2, {
      'args': {'model': 'default', 'effort': 'low'},
    });
  });

  testWidgets('while on: the gold fill, when it ends, and one tap back', (
    tester,
  ) async {
    final end = DateTime.now().add(const Duration(days: 3));
    final relay = await _pump(
      tester,
      now: {
        'model': 'claude-opus-5-6',
        'until': end.millisecondsSinceEpoch ~/ 1000,
      },
    );
    expect(_on(tester), isTrue);
    await _tap(tester, 'override');
    final chip = tester.widget<ChoiceChip>(
      find.byKey(const ValueKey('override-model-claude-opus-5-6')),
    );
    expect(chip.selected, isTrue);
    final shown = tester.widget<Text>(find.byKey(const Key('override-end')));
    expect(shown.data, contains('${end.day}'));
    await _tap(tester, 'override-off');
    expect(relay.sent.single.$2, {
      'args': {'model': 'default', 'effort': 'default'},
    });
  });
}

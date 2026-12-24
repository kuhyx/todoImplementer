/// The rows under a card sheet: Done when, model and effort.
library;

import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:todo_implementer/ui/board/done_when_row.dart';
import 'package:todo_implementer/ui/load_progress.dart';

import '../support/card_sheet_open.dart';
import '../support/fakes.dart';

void main() {
  testWidgets('[56478566] done when needs text, sends it and stays open', (
    tester,
  ) async {
    final relay = await openCardSheet(
      tester,
      needsCard([action('start', enabled: false), action('done-when')]),
    );
    await tester.tap(find.byKey(const ValueKey('action-done-when')));
    await tester.pump();
    expect(relay.acts, isEmpty);
    await tester.enterText(
      find.byKey(const Key('done-when-text')),
      ' it works ',
    );
    await tester.tap(find.byKey(const ValueKey('action-done-when')));
    await tester.pumpAndSettle();
    expectSent(relay.acts.single, 'task_done_when', {
      'card': 'c1',
      'args': {'text': 'it works'},
    });
    expect(find.byKey(const ValueKey('action-start')), findsOneWidget);
  });

  testWidgets('a refused start says why and goes to the done when input', (
    tester,
  ) async {
    // kuhy, 2026-12-20: "did NOT inform me about it and worst yet did not
    // just give me the input to fill with done when"
    await openCardSheet(
      tester,
      needsCard([action('start', enabled: false), action('done-when')]),
    );
    expect(find.text(doneWhy), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('action-start')));
    await tester.pump();
    final field = tester.widget<TextField>(
      find.byKey(const Key('done-when-text')),
    );
    expect(field.focusNode!.hasFocus, isTrue);
    await tester.pump(const Duration(seconds: 9)); // the reason's tooltip goes
  });

  testWidgets('[b5c887e4] the effort row beside a refused start sends '
      'task_effort', (tester) async {
    final effort = {
      ...action('effort', value: 'high'),
      'choices': [
        {'id': 'high', 'label': 'high', 'note': 'default'},
        {'id': 'max', 'label': 'max'},
      ],
    };
    final relay = await openCardSheet(
      tester,
      needsCard([action('start', enabled: false), effort]),
    );
    await tester.tap(find.byKey(const ValueKey('effort-max')));
    await tester.pumpAndSettle();
    expectSent(relay.acts.single, 'task_effort', {
      'card': 'c1',
      'args': {'effort': 'max'},
    });
  });

  testWidgets('a running card sets its effort and model beside the message '
      'box', (tester) async {
    // kuhy, 2026-12-22: "i am not able to set effort level in todo
    // implementrr mobile app"
    final effort = {
      ...action('effort', value: 'high'),
      'choices': [
        {'id': 'high', 'label': 'high', 'note': 'default'},
        {'id': 'max', 'label': 'max'},
      ],
    };
    final model = {
      ...action('model', value: 'claude-opus-5-5'),
      'choices': [
        {'id': 'claude-opus-5-5', 'label': 'Opus 5.5'},
        {'id': 'claude-haiku-5-5', 'label': 'Haiku 5.5'},
      ],
    };
    final relay = await openCardSheet(
      tester,
      needsCard([action('send'), model, effort]),
    );
    expect(find.byKey(const ValueKey('sheet-pickers-1')), findsOneWidget);
    expect(
      find.byKey(const ValueKey('model-claude-haiku-5-5')),
      findsOneWidget,
    );
    expect(find.byKey(const Key('send-text')), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('effort-max')));
    await tester.pumpAndSettle();
    expectSent(relay.acts.single, 'task_effort', {
      'card': 'c1',
      'args': {'effort': 'max'},
    });
  });

  for (final (id, box) in [
    ('done-when', 'done-when-text'),
    ('send', 'send-text'),
  ]) {
    testWidgets('$id shows its steps on a line above its row', (tester) async {
      final relay = await openCardSheet(tester, needsCard([action(id)]));
      await tester.enterText(find.byKey(Key(box)), 'hi');
      relay.gate = Completer<void>();
      await tester.tap(find.byKey(ValueKey('action-$id')));
      await tester.pump(); // a row too narrow for the line fails here
      final line = tester.getRect(find.byType(LoadProgress));
      expect(
        line.bottom,
        lessThanOrEqualTo(tester.getRect(find.byKey(Key(box))).top),
      );
      expect(find.byType(LoadRing), findsOneWidget);
      relay.gate!.complete();
      await tester.pumpAndSettle();
      expect(find.byType(LoadProgress), findsNothing);
    });
  }
}

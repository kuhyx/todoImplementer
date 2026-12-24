import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/board/board_page.dart';
import 'package:todo_implementer/ui/board/card_picks.dart';
import 'package:todo_implementer/ui/board/model_picker.dart';

import '../support/fakes.dart';
import '../support/session_fakes.dart';

const _choices = [
  {'id': 'claude-fable-5-2', 'label': 'Fable 5.2'},
  {'id': 'claude-opus-5-5', 'label': 'Opus 5.5', 'note': 'default'},
  {'id': 'claude-sonnet-5-5', 'label': 'Sonnet 5.5'},
];

Json _picker({bool enabled = true, String value = 'claude-opus-5-5'}) => {
  ...action('model', enabled: enabled, value: value),
  'choices': _choices,
};

Future<FakeRelay> _open(
  WidgetTester tester,
  Json pick, {
  String column = 'running',
  String status = 'working',
  List<Json> before = const [],
  String? session,
}) async {
  pixel6a(tester);
  final relay = FakeRelay();
  if (session != null) {
    relay
      ..outcomes['task_detail'] = RelayOk({'session_id': session})
      ..outcomes['session_transcript'] = RelayOk(pageJson(session, const []));
  }
  await tester.pumpWidget(
    MaterialApp(
      theme: buildDarkTheme(),
      home: Scaffold(body: BoardPage(relay: relay)),
    ),
  );
  final c = {
    ...card('c1', column: column, status: status, actions: [...before, pick]),
    'model': 'Opus 5.5', // an older server's label: the app draws none
  };
  relay.push(boardJson([c]));
  await tester.pumpAndSettle();
  await tester.tap(find.byKey(const ValueKey('card-c1')));
  await tester.pumpAndSettle();
  return relay;
}

void main() {
  testWidgets(
    '[T2477] the sheet shows the model only on its button; a tap pins another',
    (tester) async {
      final relay = await _open(tester, _picker());
      expect(find.byKey(const Key('card-model')), findsNothing);
      expect(
        find.text('Opus 5.5'),
        findsOneWidget,
      ); // its button, no label beside it
      expect(find.byKey(const ValueKey('action-model')), findsNothing);
      final pinned = tester.widget<ChoiceChip>(
        find.byKey(const ValueKey('model-claude-opus-5-5')),
      );
      expect(pinned.selected, isTrue);
      await tester.tap(find.byKey(const ValueKey('model-claude-fable-5-2')));
      await tester.pumpAndSettle();
      expect(relay.acts.single.$1, 'task_model');
      expect(relay.acts.single.$2, {
        'card': 'c1',
        'args': {'model': 'claude-fable-5-2'},
      });
    },
  );

  testWidgets('[T2470] the default model carries the default glyph inline', (
    tester,
  ) async {
    await _open(tester, _picker(value: 'claude-sonnet-5-5'));
    expect(find.byKey(const ValueKey('model-default')), findsNothing);
    final opus = find.byKey(const ValueKey('model-claude-opus-5-5'));
    expect(
      find.descendant(of: opus, matching: find.byIcon(Icons.auto_mode)),
      findsOneWidget,
    );
    expect(find.byIcon(Icons.auto_mode), findsOneWidget);
    final sonnet = tester.widget<ChoiceChip>(
      find.byKey(const ValueKey('model-claude-sonnet-5-5')),
    );
    expect(sonnet.selected, isTrue);
  });

  testWidgets('[T2478] a Backlog card offers the picker beside Start', (
    tester,
  ) async {
    final relay = await _open(
      tester,
      _picker(),
      column: 'backlog',
      status: 'backlog',
      before: [action('start')],
    );
    expect(find.byKey(const ValueKey('action-start')), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('model-claude-sonnet-5-5')));
    await tester.pumpAndSettle();
    expect(relay.acts.single.$1, 'task_model');
  });

  testWidgets(
    '4789e9db a tap shows at once, the sheet stays, a refusal undoes',
    (tester) async {
      final relay = await _open(tester, _picker());
      bool on(String id) =>
          tester.widget<ChoiceChip>(find.byKey(ValueKey('model-$id'))).selected;
      await tester.tap(find.byKey(const ValueKey('model-claude-fable-5-2')));
      await tester.pumpAndSettle();
      expect(on('claude-fable-5-2'), isTrue); // the board still says Opus
      expect(on('claude-opus-5-5'), isFalse);
      relay.outcomes['task_model'] = const RelayFailed(code: 'x', error: 'no');
      await tester.tap(find.byKey(const ValueKey('model-claude-sonnet-5-5')));
      await tester.pumpAndSettle();
      expect(on('claude-sonnet-5-5'), isFalse);
      expect(find.byKey(const Key('sheet-failure')), findsOneWidget);
    },
  );

  bool chosen(WidgetTester tester, String id) =>
      tester.widget<ChoiceChip>(find.byKey(ValueKey('model-$id'))).selected;

  testWidgets('4789e9db a late refusal of an older tap changes nothing', (
    tester,
  ) async {
    final relay = await _open(tester, _picker());
    final first = Completer<void>();
    relay
      ..gate = first
      ..scripts['task_model'] = [const RelayOk({})];
    await tester.tap(find.byKey(const ValueKey('model-claude-fable-5-2')));
    await tester.pump();
    expect(chosen(tester, 'claude-fable-5-2'), isTrue); // no answer yet
    relay.gate = null;
    // The second tap is answered first; then the first one is refused.
    await tester.tap(find.byKey(const ValueKey('model-claude-sonnet-5-5')));
    await tester.pumpAndSettle();
    relay.scripts['task_model'] = [const RelayFailed(code: 'x', error: 'late')];
    first.complete();
    await tester.pumpAndSettle();
    expect(chosen(tester, 'claude-sonnet-5-5'), isTrue);
    expect(find.byKey(const Key('sheet-failure')), findsNothing);
  });

  testWidgets('4789e9db a pick the PC never answers goes back, with a glyph', (
    tester,
  ) async {
    final relay = await _open(tester, _picker());
    relay.gate = Completer<void>(); // never completed: the PC is off
    await tester.tap(find.byKey(const ValueKey('model-claude-fable-5-2')));
    await tester.pump(kPickPatience - const Duration(seconds: 1));
    expect(chosen(tester, 'claude-fable-5-2'), isTrue);
    expect(find.byKey(const Key('sheet-failure')), findsNothing);
    await tester.pump(const Duration(seconds: 2));
    await tester.pumpAndSettle();
    expect(chosen(tester, 'claude-opus-5-5'), isTrue);
    expect(find.byKey(const Key('sheet-failure')), findsOneWidget);
  });

  testWidgets('4789e9db a pick survives closing the panel it sits in', (
    tester,
  ) async {
    final relay = await _open(
      tester,
      _picker(),
      before: [action('send')],
      session: 's1',
    );
    Future<void> more() async {
      await tester.tap(find.byKey(const ValueKey('sheet-more')));
      await tester.pumpAndSettle();
    }

    await more();
    final answer = Completer<void>();
    relay.gate = answer;
    await tester.tap(find.byKey(const ValueKey('model-claude-fable-5-2')));
    await tester.pump();
    await more(); // closed while the answer is out
    expect(find.byType(ModelPicker), findsNothing);
    answer.complete();
    await tester.pumpAndSettle();
    await more();
    expect(chosen(tester, 'claude-fable-5-2'), isTrue);
  });

  test('4789e9db what a pick hold shows', () {
    final hold = PickHold();
    expect(hold.shown('a'), 'a');
    // Accepted, then a second one refused: the accepted one stays.
    hold.answer(hold.tap('b'), taken: true);
    hold.answer(hold.tap('c'), taken: false);
    expect(hold.shown('a'), 'b');
    // Back to a refused id while its first try is still out.
    final one = hold.tap('c');
    hold.tap('d');
    final three = hold.tap('c');
    hold.answer(one, taken: false);
    expect(hold.shown('a'), 'c');
    // An accepted pick outdates the taps before it.
    hold.answer(three, taken: true);
    expect(hold.shown('a'), 'c');
    // A server value moving under a tap in flight does not undo the tap...
    final late = hold.tap('d');
    expect(hold.shown('e'), 'd');
    hold.answer(late, taken: false);
    // ...and once nothing is out, the server's new value wins.
    expect(hold.shown('e'), 'e');
  });

  testWidgets('[T2220] a disabled picker sends nothing', (tester) async {
    final relay = await _open(tester, _picker(enabled: false));
    await tester.tap(find.byKey(const ValueKey('model-claude-opus-5-5')));
    await tester.pumpAndSettle();
    expect(relay.acts, isEmpty);
  });
}

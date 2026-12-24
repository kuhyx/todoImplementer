import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/board/board_page.dart';
import 'package:todo_implementer/ui/board/card_kinds.dart';
import 'package:todo_implementer/ui/load_progress.dart';
import 'package:todo_implementer/ui/sessions/transcript_view.dart';

import '../support/card_sheet_open.dart';
import '../support/fakes.dart';
import '../support/session_fakes.dart';

void main() {
  test('kind of an action id', () {
    expect(kindOf('spec-ok'), 'task_spec_ok');
    expect(kindOf('lesson-approve'), 'task_lesson_approve');
  });

  testWidgets('start sends no args and closes on success', (tester) async {
    final relay = await openCardSheet(tester, needsCard([action('start')]));
    await tester.tap(find.byKey(const ValueKey('action-start')));
    await tester.pumpAndSettle();
    expectSent(relay.acts.single, 'task_start', {'card': 'c1', 'args': {}});
    expect(find.byKey(const ValueKey('action-start')), findsNothing);
  });

  testWidgets('a card with a session shows its transcript, as a session '
      'sheet does', (tester) async {
    final c = needsCard([action('send')]);
    final relay = FakeRelay();
    relay.outcomes['session_transcript'] = RelayOk(
      pageJson('s1', [entryJson('reply', text: 'all green')]),
    );
    pixel6a(tester);
    relay.outcomes['task_detail'] = RelayOk({
      'card': c,
      'session_id': 's1',
      'body': 'the note',
    });
    await tester.pumpWidget(
      MaterialApp(
        theme: buildDarkTheme(),
        home: Scaffold(body: BoardPage(relay: relay)),
      ),
    );
    relay.push(boardJson([c]));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('card-c1')));
    await tester.pumpAndSettle();
    expect(find.byType(TranscriptView), findsOneWidget);
    expect(find.textContaining('all green'), findsOneWidget);
    expect(find.text('the note'), findsNothing);
    final read = relay.sent.firstWhere((s) => s.$1 == 'session_transcript');
    expect(read.$2['id'], 's1');
  });

  testWidgets('[0a14297a] a Needs you card says why, in words', (tester) async {
    await openCardSheet(
      tester,
      needsCard(
        [action('start')],
        needs: {...needsJson('action'), 'text': 'start: still not code: x'},
      ),
      detail: {'session_id': null, 'body': 'the note'},
    );
    final line = find.byKey(const Key('sheet-needs'));
    expect(line, findsOne);
    expect(
      find.descendant(
        of: line,
        matching: find.textContaining('still not code'),
      ),
      findsOne,
    );
  });

  testWidgets('[T1680] a permission block shows its command', (tester) async {
    await openCardSheet(
      tester,
      needsCard(
        [action('go')],
        needs: {...needsJson('permission'), 'command': 'chmod u+w /etc/x'},
      ),
      detail: {'session_id': null, 'body': 'the note'},
    );
    expect(find.text('chmod u+w /etc/x'), findsOne);
  });

  testWidgets('[2ed6252f] a permission prompt shows its command with Allow and '
      'Deny, and goes once answered', (tester) async {
    Json asks(String id) => needsCard(
      [action('send'), action('allow', value: id), action('deny', value: id)],
      needs: {
        ...needsJson('permission'),
        'command': 'rm -rf build',
        'unseen': true,
      },
    );
    final calm = needsCard([action('send')]);
    final relay = await openCardSheet(
      tester,
      calm,
      detail: {'session_id': 's1', 'body': '', 'card': calm},
    );
    expect(find.text('Allow'), findsNothing);

    // it comes up while the sheet is open
    relay.outcomes['task_detail'] = RelayOk({
      'session_id': 's1',
      'body': '',
      'card': asks('p1'),
    });
    relay.push(boardJson([asks('p1')]));
    await tester.pumpAndSettle();
    expect(find.text('rm -rf build'), findsOne);
    expect(find.byKey(const Key('prompt-deny')), findsOne);

    relay.outcomes['task_detail'] = RelayOk({
      'session_id': 's1',
      'body': '',
      'card': calm,
    });
    await tester.tap(find.byKey(const Key('prompt-allow')));
    await tester.pumpAndSettle();
    final sent = relay.sent.where((s) => s.$1 == 'task_allow').single;
    expect(sent.$2, {
      'card': 'c1',
      'args': {'ask': 'p1'},
    });
    expect(find.byKey(const Key('prompt-allow')), findsNothing);
    expect(find.byKey(const Key('send-text')), findsOne); // the sheet stays
  });

  testWidgets('[2ed6252f] the open sheet says that his No stopped Claude once '
      'the board knows', (tester) async {
    final calm = needsCard([action('send')]);
    final relay = await openCardSheet(
      tester,
      calm,
      detail: {'session_id': 's1', 'body': '', 'card': calm},
    );
    expect(find.byKey(const Key('sheet-needs')), findsNothing);

    // no prompt before or after: only the reason the card waits is new
    final stopped = needsCard(
      [action('send')],
      needs: {...needsJson('action'), 'text': 'You said No', 'unseen': true},
    );
    relay.outcomes['task_detail'] = RelayOk({
      'session_id': 's1',
      'body': '',
      'card': stopped,
    });
    relay.push(boardJson([stopped]));
    await tester.pumpAndSettle();
    expect(find.text('You said No'), findsOne);

    // the same board again reads nothing
    final reads = relay.sent.where((s) => s.$1 == 'task_detail').length;
    relay.push(boardJson([stopped]));
    await tester.pumpAndSettle();
    expect(relay.sent.where((s) => s.$1 == 'task_detail'), hasLength(reads));
  });

  testWidgets('a card with no session yet shows its note', (tester) async {
    final relay = await openCardSheet(
      tester,
      needsCard([action('start')]),
      detail: {'session_id': null, 'body': 'the note'},
    );
    expect(find.text('the note'), findsOneWidget);
    expect(find.byType(TranscriptView), findsNothing);
    expect(relay.sent.map((s) => s.$1), ['task_detail']);
  });

  testWidgets('[T2314] a task_detail with no answer ends in the glyph', (
    tester,
  ) async {
    pixel6a(tester);
    final relay = FakeRelay()..gate = Completer<void>();
    await tester.pumpWidget(
      MaterialApp(
        theme: buildDarkTheme(),
        home: Scaffold(body: BoardPage(relay: relay)),
      ),
    );
    relay.push(
      boardJson([
        needsCard([action('start')]),
      ]),
    );
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('card-c1')));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 500));
    await tester.pump(kDetailPatience + const Duration(seconds: 1));
    final glyph = tester.widget<Icon>(find.byKey(const Key('sheet-failure')));
    expect(glyph.icon, Icons.timer_off_outlined);
    relay.gate!.complete();
  });

  testWidgets('a detail the PC does not send shows the glyph', (tester) async {
    pixel6a(tester);
    final relay = FakeRelay()
      ..outcomes['task_detail'] = const RelayFailed(
        code: 'not_found',
        error: 'gone',
      );
    await tester.pumpWidget(
      MaterialApp(
        theme: buildDarkTheme(),
        home: Scaffold(body: BoardPage(relay: relay)),
      ),
    );
    relay.push(
      boardJson([
        needsCard([action('start')]),
      ]),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('card-c1')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('sheet-failure')), findsOneWidget);
    expect(find.byKey(const ValueKey('action-start')), findsOneWidget);
  });

  testWidgets('start without the option sends no args; spinner while busy', (
    tester,
  ) async {
    final relay = await openCardSheet(
      tester,
      needsCard([action('start'), action('go')]),
    );
    relay.gate = Completer<void>();
    await tester.tap(find.byKey(const ValueKey('action-start')));
    await tester.pump();
    expect(find.byType(LoadProgress), findsOneWidget);
    expect(find.byType(LoadRing), findsOneWidget); // in the pressed button
    relay.gate!.complete();
    await tester.pumpAndSettle();
    expect(relay.acts.single.$2['args'], <String, dynamic>{});
  });

  testWidgets('confirm actions fire on hold only', (tester) async {
    final relay = await openCardSheet(
      tester,
      needsCard([action('ship', confirm: true)]),
    );
    await tester.tap(find.byKey(const ValueKey('action-ship')));
    await tester.pump();
    expect(relay.acts, isEmpty);
    await tester.longPress(find.byKey(const ValueKey('action-ship')));
    await tester.pumpAndSettle();
    expect(relay.acts.single.$1, 'task_ship');
  });

  testWidgets('a refusal shows its glyph and stays open', (tester) async {
    final relay = await openCardSheet(
      tester,
      needsCard([
        action('cancel'),
        action('rerun', enabled: false),
      ], needs: needsJson('permission', command: 'grant me')),
    );
    relay.outcomes['task_cancel'] = const RelayFailed(
      code: 'disabled',
      error: 'no',
    );
    await tester.tap(find.byKey(const ValueKey('action-cancel')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('sheet-failure')), findsOneWidget);
    // The disabled action carries its block badge and cannot be pressed.
    await tester.tap(find.byKey(const ValueKey('action-rerun')));
    await tester.pump();
    expect(relay.acts.length, 1);
    expect(find.byIcon(Icons.block), findsWidgets);
  });

  testWidgets('copy actions use the clipboard, not the PC', (tester) async {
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
    final relay = await openCardSheet(
      tester,
      needsCard([
        action('copy-resume', value: 'claude -r x'),
        action('copy-fix'),
      ]),
    );
    await tester.tap(find.byKey(const ValueKey('action-copy-resume')));
    await tester.pumpAndSettle();
    expect(copied, 'claude -r x');
    await tester.tap(find.byKey(const ValueKey('action-copy-fix')));
    await tester.pumpAndSettle();
    expect(copied, '');
    expect(relay.acts, isEmpty);
  });

  testWidgets('send needs text, then sends it', (tester) async {
    final relay = await openCardSheet(tester, needsCard([action('send')]));
    await tester.tap(find.byKey(const ValueKey('action-send')));
    await tester.pump();
    expect(relay.acts, isEmpty);
    await tester.enterText(find.byKey(const Key('send-text')), ' hi ');
    await tester.tap(find.byKey(const ValueKey('action-send')));
    await tester.pumpAndSettle();
    expectSent(relay.acts.single, 'task_send', {
      'card': 'c1',
      'args': {'text': 'hi'},
    });
  });
}

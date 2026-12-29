import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/board/first_picture.dart';
import 'package:todo_implementer/ui/load_progress.dart';
import 'package:todo_implementer/ui/sessions/sessions_page.dart';
import 'package:todo_implementer/ui/sort_row.dart';

import '../support/fakes.dart';
import '../support/session_fakes.dart';

const _a = 'aaaaaaaa-0000-4000-8000-000000000001';
const _b = 'bbbbbbbb-0000-4000-8000-000000000002';
const _m = 'cccccccc-0000-4000-8000-000000000003';

List<Json> _rows([int extra = 0]) => [
  sessionJson(id: _a, title: 'alpha', project: 'one'),
  sessionJson(id: _b, title: 'beta', project: 'two', status: 'running'),
  sessionJson(
    id: _m,
    title: 'hand',
    status: 'done',
    done: true,
    mark: 'manual',
  ),
  for (var i = 0; i < extra; i++) sessionJson(title: 'more $i'),
];

Future<(FakeRelay, FakeSessionsFeed)> _pump(
  WidgetTester tester, {
  double keyboard = 0,
  bool desktop = false,
}) async {
  pixel6a(tester, keyboard: keyboard);
  if (desktop) tester.view.physicalSize = const Size(2400, 1600);
  final relay = FakeRelay();
  for (final verb in ['resume', 'mark', 'delete', 'answer']) {
    relay.outcomes['session_$verb'] = const RelayOk({
      'ok': true,
      'refused': false,
      'summary': 'ok',
    });
  }
  final feed = FakeSessionsFeed();
  await tester.pumpWidget(
    MaterialApp(
      theme: buildDarkTheme(),
      home: Scaffold(
        body: SafeArea(
          child: SessionsPage(
            feed: feed.feed,
            relay: relay,
            clock: () => sessionsNow,
          ),
        ),
      ),
    ),
  );
  return (relay, feed);
}

Finder _tile(String id) => find.byKey(ValueKey('session-$id'));

Future<void> _openSheet(WidgetTester tester, String id) async {
  await tester.tap(_tile(id));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('waits for the PC with a loader', (tester) async {
    await _pump(tester);
    expect(find.byType(LoadProgress), findsOneWidget);
  });

  testWidgets("the server's still list stays until the list is there", (
    tester,
  ) async {
    tester.binding.resetFirstFrameSent();
    firstPicture.hold(still: true);
    var drawn = false;
    unawaited(firstPicture.drawn.then((_) => drawn = true));
    final (_, feed) = await _pump(tester);
    await tester.pump(const Duration(milliseconds: 500));
    expect(tester.binding.sendFramesToEngine, isFalse);
    expect(drawn, isFalse); // the page keeps its picture
    feed.push(_rows());
    await tester.pumpAndSettle();
    expect(tester.binding.sendFramesToEngine, isTrue);
    expect(drawn, isTrue);
    expect(_tile(_a), findsOneWidget);
  });

  for (final keyboard in [0.0, 300.0]) {
    testWidgets('fits one Pixel 6a screen, pages sideways (kb $keyboard)', (
      tester,
    ) async {
      final (_, feed) = await _pump(tester, keyboard: keyboard);
      feed.push(_rows(40));
      await tester.pumpAndSettle();
      expect(_tile(_a), findsOneWidget);
      expect(_tile(_m), findsNothing); // done rows hide by default
      expect(find.text('42/43'), findsOneWidget);
      expectNoVerticalScroll(tester);
      expect(find.byType(PageView), findsOneWidget);
    });
  }

  testWidgets('chips, search, sort, filters and reset', (tester) async {
    final (_, feed) = await _pump(tester);
    feed.push(_rows());
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('chip-running')));
    await tester.pumpAndSettle();
    expect(_tile(_a), findsNothing);
    expect(_tile(_b), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('chip-running')));
    await tester.enterText(find.byKey(const Key('sessions-search')), 'alp');
    await tester.pumpAndSettle();
    expect(_tile(_b), findsNothing);
    await tester.enterText(find.byKey(const Key('sessions-search')), '');
    await tester.tap(find.byKey(const Key('sessions-sort')));
    await tester.pumpAndSettle();
    for (final word in ['Status', 'Age', 'Project', 'Title', 'Done']) {
      expect(find.widgetWithText(SortRow, word), findsOneWidget, reason: word);
    }
    await tester.tap(find.byKey(const ValueKey('sort-title')));
    await tester.pumpAndSettle();
    expect(find.byIcon(Icons.arrow_upward), findsOneWidget);
    await tester.tap(find.byKey(const Key('sessions-sort')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('sort-title')));
    await tester.pumpAndSettle();
    expect(find.byIcon(Icons.arrow_downward), findsOneWidget);
    // Filter sheet: project, idle days, mark, show done.
    await tester.tap(find.byKey(const Key('sessions-filters')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('filter-project')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('two').last);
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('filter-idle')), '0');
    await tester.enterText(find.byKey(const Key('filter-idle')), '2');
    await tester.enterText(find.byKey(const Key('filter-idle')), '');
    await tester.tap(find.byIcon(Icons.person_outline));
    await tester.pumpAndSettle();
    await tester.tap(find.byIcon(Icons.select_all).last);
    await tester.tap(find.byKey(const Key('filter-done')));
    await tester.pumpAndSettle();
    await tester.tapAt(const Offset(10, 10)); // close the sheet
    await tester.pumpAndSettle();
    expect(_tile(_b), findsOneWidget);
    expect(_tile(_a), findsNothing);
    await tester.tap(find.byKey(const Key('sessions-reset')));
    await tester.pumpAndSettle();
    expect(_tile(_a), findsOneWidget);
    expect(find.byKey(const Key('sessions-reset')), findsNothing);
  });

  testWidgets('an empty result shows the page glyph', (tester) async {
    final (_, feed) = await _pump(tester);
    feed.push(const []);
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('sessions-empty')), findsOneWidget);
  });

  testWidgets('sheet: details, copy, mark, hold-to-delete, refusal', (
    tester,
  ) async {
    final copied = mockClipboard(tester);
    final (relay, feed) = await _pump(tester);
    feed.push(_rows());
    await tester.pumpAndSettle();
    await _openSheet(tester, _a);
    await tester.tap(find.byKey(const Key('session-more')));
    await tester.pumpAndSettle();
    expect(find.text('/home/u/src/one'), findsNothing); // slim
    await tester.tap(find.byKey(const Key('session-show-all')));
    await tester.pumpAndSettle();
    expect(find.text('/home/u/src/one'), findsOneWidget);
    expect(find.byKey(const Key('session-resume')), findsNothing); // phone
    await tester.tap(find.byKey(const Key('session-copy')));
    await tester.pumpAndSettle();
    expect(copied.value, contains('--resume $_a'));
    await tester.tap(find.byKey(const Key('session-mark')));
    await tester.pumpAndSettle();
    expect(relay.acts[0].$1, 'session_mark');
    expect(relay.acts[0].$2, {
      'args': {'id': _a, 'mark': 'done'},
    });
    expect(relay.acts[1].$1, 'snapshot_refresh');
    expect(find.byKey(const Key('session-outcome')), findsOneWidget);
    // A tap on delete only buzzes; the long press sends.
    await tester.tap(find.byKey(const Key('session-delete')));
    expect(relay.acts, hasLength(2));
    relay.outcomes['session_delete'] = const RelayOk({
      'ok': false,
      'refused': true,
      'summary': 'written in the last 10 minutes',
    });
    await tester.longPress(find.byKey(const Key('session-delete')));
    await tester.pumpAndSettle();
    expect(relay.acts.last.$1, 'session_delete');
    expect(find.byIcon(Icons.lock_outline), findsWidgets);
    await tester.tapAt(const Offset(10, 10));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('sessions-failure')), findsOneWidget);
    await tester.tap(find.byKey(const Key('sessions-copy-errors')));
    expect(copied.value, 'written in the last 10 minutes');
    // A later write that goes through clears the glyph; the errors stay.
    await _openSheet(tester, _a);
    await tester.tap(find.byKey(const Key('session-more')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('session-mark')));
    await tester.pumpAndSettle();
    await tester.tapAt(const Offset(10, 10));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('sessions-failure')), findsNothing);
    expect(find.byKey(const Key('sessions-copy-errors')), findsOneWidget);
  });

  testWidgets('sheet: unmark a hand mark, resume on a desktop', (tester) async {
    final (relay, feed) = await _pump(tester, desktop: true);
    feed.push(_rows());
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('sessions-filters')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('filter-done')));
    await tester.tapAt(const Offset(10, 10));
    await tester.pumpAndSettle();
    await _openSheet(tester, _m);
    await tester.tap(find.byKey(const Key('session-more')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('session-mark')), findsNothing);
    relay.gate = Completer();
    await tester.tap(find.byKey(const Key('session-unmark')));
    await tester.pump();
    expect(find.byType(LoadProgress), findsOneWidget);
    relay.gate!.complete();
    await tester.pumpAndSettle();
    expect(relay.acts.first.$2, {
      'args': {'id': _m, 'mark': null},
    });
    await tester.tap(find.byKey(const Key('session-resume')));
    await tester.pumpAndSettle();
    expect(relay.acts.last.$1, 'session_resume');
    expect(relay.acts.where((s) => s.$1 == 'snapshot_refresh'), hasLength(1));
  });

  testWidgets('[b6f1e5cb] his own session at a prompt offers Allow and Deny '
      'for that prompt, and hides them once answered', (tester) async {
    final long = [for (var i = 0; i < 60; i++) 'rm -rf /tmp/x$i'].join('\n');
    final (relay, feed) = await _pump(tester);
    List<Json> rows([Json? asking]) => [
      sessionJson(id: _a, title: 'alpha', status: 'running', asking: asking),
    ];
    Json asks(String id, String command) => {
      'id': id,
      'command': command,
      'reason': 'It removes files.',
    };
    feed.push(rows());
    await tester.pumpAndSettle();
    await _openSheet(tester, _a);
    expect(find.text('Allow'), findsNothing);

    // it comes up while the sheet is open; the whole command is there
    feed.push(rows(asks('p1', long)));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    expect(find.text(long), findsOne);
    expect(find.text('It removes files.'), findsOne);

    relay.gate = Completer();
    await tester.tap(find.byKey(const Key('session-allow')));
    await tester.pump();
    expect(find.byType(LoadProgress), findsOne);
    await tester.tap(find.byKey(const Key('session-deny'))); // too late
    relay.gate!.complete();
    relay.gate = null;
    await tester.pumpAndSettle();
    expect(relay.acts.map((s) => s.$1), ['session_answer', 'snapshot_refresh']);
    expect(relay.acts.first.$2, {
      'args': {'id': _a, 'ask': 'p1', 'allow': true},
    });
    expect(find.text('Allow'), findsNothing);

    // the next prompt is a new question; a refused answer keeps it up
    feed.push(rows(asks('p2', 'rm -rf build')));
    await tester.pumpAndSettle();
    relay.outcomes['session_answer'] = const RelayOk({
      'ok': false,
      'refused': true,
      'summary': 'that prompt is gone',
    });
    await tester.tap(find.byKey(const Key('session-deny')));
    await tester.pumpAndSettle();
    expect(relay.acts.last.$2, {
      'args': {'id': _a, 'ask': 'p2', 'allow': false},
    });
    expect(find.byKey(const Key('session-outcome')), findsOne);
    expect(find.text('rm -rf build'), findsOne);

    feed.push(rows());
    await tester.pumpAndSettle();
    expect(find.text('Allow'), findsNothing);
  });
}

// kuhy, 2026-12-23: a card link loads within 1 s: its sheet is there with the
// board's first frame, without the 250 ms slide of a tapped one.
import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/board/board_page.dart';
import 'package:todo_implementer/ui/board/first_picture.dart';
import 'package:todo_implementer/ui/load_progress.dart';

import '../support/fakes.dart';
import '../support/session_fakes.dart';

void main() {
  testWidgets('a linked card shows without the slide', (tester) async {
    pixel6a(tester);
    final relay = FakeRelay();
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: BoardPage(relay: relay, openCard: ValueNotifier('c1')),
        ),
      ),
    );
    relay.push(
      boardJson([
        card('c1', actions: [action('send')]),
      ]),
    );
    for (var i = 0; i < 4; i++) {
      await tester.pump(); // no time passes
    }
    final at = tester.getRect(find.byKey(const Key('send-text')));
    await tester.pumpAndSettle();
    expect(tester.getRect(find.byKey(const Key('send-text'))), at);
  });

  testWidgets('the first picture has the linked card and its session', (
    tester,
  ) async {
    pixel6a(tester);
    tester.binding.resetFirstFrameSent();
    firstPicture.hold();
    final read = Completer<void>();
    final relay = FakeRelay()
      ..gate = read
      ..outcomes['task_detail'] = RelayOk({
        'card': card('c1', actions: [action('send')]),
        'session_id': 's1',
        'body': 'the note',
      })
      ..outcomes['session_transcript'] = RelayOk(
        pageJson('s1', [entryJson('reply', text: 'all green')]),
      );
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: BoardPage(relay: relay, openCard: ValueNotifier('c1')),
        ),
      ),
    );
    relay.push(
      boardJson([
        card('c1', actions: [action('send')]),
      ]),
    );
    for (var i = 0; i < 4; i++) {
      await tester.pump();
    }
    // the sheet is there, its session is not read: nothing is drawn yet
    expect(find.byKey(const Key('send-text')), findsOneWidget);
    expect(tester.binding.sendFramesToEngine, isFalse);
    read.complete();
    while (!tester.binding.sendFramesToEngine) {
      await tester.pump();
    }
    await tester.pump();
    expect(find.byKey(const Key('transcript-wait')), findsNothing);
    expect(find.textContaining('all green'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('without a link the board is the first picture', (tester) async {
    pixel6a(tester);
    tester.binding.resetFirstFrameSent();
    firstPicture.hold();
    final relay = FakeRelay();
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: BoardPage(relay: relay)),
      ),
    );
    expect(tester.binding.sendFramesToEngine, isFalse);
    relay.push(boardJson([card('c1')]));
    await tester.pump();
    await tester.pump();
    expect(tester.binding.sendFramesToEngine, isTrue);
    await tester.pumpAndSettle();
  });

  testWidgets('a slow PC still gets its loader', (tester) async {
    tester.binding.resetFirstFrameSent();
    firstPicture.hold();
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: BoardPage(relay: FakeRelay())),
      ),
    );
    expect(tester.binding.sendFramesToEngine, isFalse);
    await tester.pump(const Duration(milliseconds: 400));
    expect(tester.binding.sendFramesToEngine, isTrue);
    expect(find.byType(LoadProgress), findsOneWidget);
  });

  testWidgets("the server's still board stays longer than a loader's wait", (
    tester,
  ) async {
    tester.binding.resetFirstFrameSent();
    firstPicture.hold(still: true);
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: BoardPage(relay: FakeRelay())),
      ),
    );
    await tester.pump(const Duration(milliseconds: 2900));
    expect(tester.binding.sendFramesToEngine, isFalse);
    await tester.pump(const Duration(milliseconds: 100));
    expect(tester.binding.sendFramesToEngine, isTrue);
  });
}

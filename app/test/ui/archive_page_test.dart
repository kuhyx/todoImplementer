import 'package:design_system/design_system.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/archive_feed.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/archive/archive_page.dart';
import 'package:todo_implementer/ui/board/note_images.dart';
import 'package:todo_implementer/ui/load_progress.dart';

import '../support/archive_fakes.dart';
import '../support/detail_harness.dart' show tinyPng;
import '../support/fakes.dart';

final _some = [
  noteJson('aaaaaaaa', text: 'Fix the door\n$kPicture\nthe blue one'),
  noteJson(
    'bbbbbbbb',
    text: 'Paint the wall',
    status: 'done',
    repo: 'kuhyx/demo',
    evidence: 'merged into aaaaaaaa (twin)',
    updated: '2026-12-29T10:00:00',
  ),
  noteJson(
    'cccccccc',
    text: 'Old idea',
    status: 'abandoned',
    priority: 'low',
    by: 'claude',
    updated: '2026-12-28T10:00:00',
  ),
];

Future<FakeRelay> _pump(
  WidgetTester tester, {
  List<Json>? notes,
  RelayOutcome? out,
  ValueNotifier<String?>? jump,
  double keyboard = 0,
  bool desktop = false,
  bool settle = true,
}) async {
  pixel6a(tester, keyboard: keyboard);
  if (desktop) tester.view.physicalSize = const Size(2400, 1600);
  final relay = FakeRelay()
    ..outcomes['notes'] = out ?? notesPage(notes ?? _some)
    ..outcomes['image_get'] = const RelayOk({
      'data_b64': tinyPng,
      'type': 'image/png',
    });
  await tester.pumpWidget(
    MaterialApp(
      theme: buildDarkTheme(),
      home: Scaffold(
        body: SafeArea(
          child: ArchivePage(
            feed: ArchiveFeed(relay: relay, store: MemoryArchiveStore()),
            jump: jump,
            clock: () => archiveNow,
          ),
        ),
      ),
    ),
  );
  if (settle) await tester.pumpAndSettle();
  return relay;
}

Finder _tile(String id) => find.byKey(ValueKey('note-$id'));
Finder _key(String key) => find.byKey(ValueKey('archive-$key'));
String _count(WidgetTester tester) => tester.widget<Text>(_key('count')).data!;

Future<void> _tap(WidgetTester tester, Finder what) async {
  await tester.tap(what);
  await tester.pumpAndSettle();
}

void main() {
  setUp(clearNoteImages);

  testWidgets('waits for the PC with a loader', (tester) async {
    await _pump(tester, settle: false);
    expect(find.byType(LoadProgress), findsOneWidget);
    await tester.pumpAndSettle();
    expect(_tile('aaaaaaaa'), findsOneWidget);
  });

  testWidgets('a PC that is away shows why, and one tap tries again', (
    tester,
  ) async {
    final relay = await _pump(
      tester,
      out: const RelayFailed(code: 'offline', error: 'away', retry: true),
    );
    expect(_key('failure'), findsOneWidget);
    relay.outcomes['notes'] = notesPage(_some);
    await _tap(tester, _key('retry'));
    expect(_tile('aaaaaaaa'), findsOneWidget);
  });

  for (final (keyboard, desktop) in [
    (0.0, false),
    (300.0, false),
    (0.0, true),
  ]) {
    testWidgets('never scrolls down (keyboard $keyboard, PC $desktop)', (
      tester,
    ) async {
      await _pump(
        tester,
        notes: [
          for (var i = 0; i < 200; i++)
            noteJson('n$i', text: 'A rather long title of a note $i ' * 4),
        ],
        keyboard: keyboard,
        desktop: desktop,
      );
      expect(tester.takeException(), isNull);
      expect(find.byKey(const Key('archive-grid')), findsOneWidget);
      expectNoVerticalScroll(tester);
    });
  }

  testWidgets('search and filters keep the notes they name', (tester) async {
    await _pump(tester);
    expect(_count(tester), '3/3');
    await tester.enterText(_key('search'), 'blue');
    await tester.pump(kSearchRest);
    await tester.pumpAndSettle();
    expect(_count(tester), '1/3');
    expect(_tile('aaaaaaaa'), findsOneWidget);
    // A slip of the finger finds the title that comes closest.
    await tester.enterText(_key('search'), 'Piant');
    await tester.pump(kSearchRest);
    await tester.pumpAndSettle();
    expect(_tile('bbbbbbbb'), findsOneWidget);
    await _tap(tester, _key('reset'));
    expect(_count(tester), '3/3');
    await _tap(tester, _key('chip-in progress'));
    expect(_key('empty'), findsOneWidget);
    await _tap(tester, _key('reset'));
    await _tap(tester, _key('chip-done'));
    expect(_count(tester), '1/3');
    await _tap(tester, _key('chip-abandoned'));
    expect(_count(tester), '2/3');
    await _tap(tester, _key('filters'));
    await _tap(tester, _key('mine'));
    await tester.tapAt(const Offset(20, 100));
    await tester.pumpAndSettle();
    expect(_count(tester), '1/3');
    expect(_tile('bbbbbbbb'), findsOneWidget);
  });

  testWidgets('a note opens whole, with its picture, and is reopened', (
    tester,
  ) async {
    final relay = await _pump(tester);
    await _tap(tester, _tile('bbbbbbbb'));
    expect(find.text('Paint the wall'), findsWidgets);
    expect(_key('evidence'), findsOneWidget);
    relay.outcomes['note_set'] = const RelayOk({
      'ok': true,
      'note': {
        'id': 'bbbbbbbb',
        'status': 'todo',
        'priority': 'medium',
        'evidence': '',
      },
    });
    await _tap(tester, _key('status-todo'));
    expect(relay.sent.last.$2, {
      'args': {'id': 'bbbbbbbb', 'status': 'todo'},
    });
    expect(_key('evidence'), findsNothing);
    expect(tester.widget<ChoiceChip>(_key('status-todo')).selected, isTrue);
  });

  testWidgets('a change the PC refused says so and stays undone', (
    tester,
  ) async {
    final relay = await _pump(tester);
    await _tap(tester, _tile('cccccccc'));
    relay.outcomes['note_set'] = const RelayFailed(code: 'no', error: 'no');
    await _tap(tester, _key('priority-high'));
    expect(_key('failure'), findsOneWidget);
    expect(tester.widget<ChoiceChip>(_key('priority-low')).selected, isTrue);
  });

  testWidgets('a merged note leads to the one that took it in', (tester) async {
    await _pump(tester);
    await _tap(tester, _tile('bbbbbbbb'));
    await _tap(tester, _key('into'));
    expect(
      find.byKey(const ValueKey('archive-sheet-aaaaaaaa')),
      findsOneWidget,
    );
    expect(find.byType(NoteThumb), findsOneWidget);
  });

  testWidgets('copies the text', (tester) async {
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
    await _pump(tester);
    await _tap(tester, _tile('cccccccc'));
    await _tap(tester, _key('copy'));
    expect(copied, 'Old idea');
  });

  testWidgets('the address opens its note once', (tester) async {
    final jump = ValueNotifier<String?>('cccccccc');
    addTearDown(jump.dispose);
    await _pump(tester, jump: jump);
    expect(
      find.byKey(const ValueKey('archive-sheet-cccccccc')),
      findsOneWidget,
    );
    expect(jump.value, isNull);
  });
}

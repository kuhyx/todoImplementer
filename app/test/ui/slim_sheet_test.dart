// kuhy, 2026-12-22: "bottom bar should be one line even on mobile top bar
// should hide everything wxcept claude reponses and thinking".
import 'package:design_system/design_system.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/sessions_feed.dart';
import 'package:todo_implementer/ui/board/board_page.dart';
import 'package:todo_implementer/ui/board/card_sheet.dart';
import 'package:todo_implementer/ui/sessions/transcript_view.dart';

import '../support/fakes.dart';
import '../support/session_fakes.dart';

Finder _key(String k) => find.byKey(Key(k));

const Json _needs = {
  'kind': 'x',
  'text': 'needs it',
  'category': 'action',
  'effort': 1,
};

Future<FakeRelay> _open(
  WidgetTester tester, {
  RelayOutcome? detail,
  String status = 'backlog',
  String? current,
  Json? needs = _needs,
  List<Json> more = const [],
}) async {
  pixel6a(tester);
  final c = card(
    'c1',
    title: 'The title',
    actions: [
      action('send'),
      action('stop'),
      ...more,
      {
        ...action('effort', value: 'high'),
        'choices': [
          {'id': 'high', 'label': 'high'},
        ],
      },
    ],
    status: status,
    needs: needs,
  );
  if (current != null) c['current'] = current;
  final relay = FakeRelay()
    ..outcomes['task_detail'] =
        detail ?? RelayOk({'card': c, 'session_id': 's1', 'body': 'the note'})
    ..outcomes['session_transcript'] = RelayOk(
      pageJson('s1', [
        entryJson('prompt', text: 'do it'),
        entryJson('thinking', text: 'let me see'),
        entryJson('tool', text: 'ls', id: 't1'),
        entryJson('reply', text: 'all green'),
      ]),
    );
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
  return relay;
}

void main() {
  testWidgets('a running card shows only Claude over one row', (tester) async {
    await _open(tester);
    expect(find.text('all green'), findsOne);
    expect(find.text('let me see'), findsOne);
    expect(find.text('do it'), findsNothing);
    expect(_key('sheet-needs'), findsNothing);
    expect(find.byKey(const ValueKey('sheet-status-backlog')), findsNothing);
    expect(find.byKey(const ValueKey('tool-t1')), findsNothing);
    expect(find.byKey(const ValueKey('effort-high')), findsNothing);
    expect(find.byKey(const ValueKey('action-stop')), findsNothing);
    final y = tester.getCenter(_key('send-text')).dy;
    for (final f in [
      _key('sheet-attach'),
      find.byKey(const ValueKey('action-send')),
      _key('sheet-more'),
    ]) {
      expect(tester.getCenter(f).dy, moreOrLessEquals(y, epsilon: 1));
    }
  });

  testWidgets('[21b9c44a] a finished card says it is his to check, over '
      "Claude's words", (tester) async {
    await _open(
      tester,
      status: 'finished',
      current: 'says done: all green',
      needs: null,
    );
    expect(find.text('says done: check it'), findsOne);
    expect(find.text('all green'), findsOne);
    expect(find.text('do it'), findsNothing); // still slim
  });

  testWidgets('[21b9c44a] a finished card whose session ended says Send '
      'resumes it', (tester) async {
    const ended = 'the session ended: Send resumes it';
    await _open(tester, status: 'finished', current: ended, needs: null);
    expect(
      find.descendant(of: _key('sheet-needs'), matching: find.text(ended)),
      findsOne,
    );
  });

  testWidgets('[21b9c44a] a card stuck at a dialog says so without a tap', (
    tester,
  ) async {
    await _open(
      tester,
      status: 'needs_you',
      needs: {..._needs, 'text': 'stuck: Trust this?', 'unseen': true},
    );
    expect(_key('sheet-needs'), findsOne);
    expect(find.text('stuck: Trust this?'), findsOne);
    expect(find.text('do it'), findsNothing); // still slim
  });

  bool dot(WidgetTester tester, Finder on) => tester
      .widgetList<Badge>(find.descendant(of: on, matching: find.byType(Badge)))
      .any((b) => b.isLabelVisible);

  testWidgets('[ff515a6f] no dot on more when nothing in there answers the '
      'need', (tester) async {
    await _open(tester, status: 'needs_you');
    expect(dot(tester, _key('sheet-more')), isFalse);
  });

  testWidgets('[ff515a6f] the dot leads to the button that answers', (
    tester,
  ) async {
    await _open(tester, status: 'needs_you', more: [action('start')]);
    expect(dot(tester, _key('sheet-more')), isTrue);
    await tester.tap(_key('sheet-more'));
    await tester.pumpAndSettle();
    expect(dot(tester, _key('sheet-more')), isFalse);
    expect(dot(tester, find.byKey(const ValueKey('action-start'))), isTrue);
    expect(dot(tester, find.byKey(const ValueKey('action-stop'))), isFalse);
  });

  testWidgets('more opens chips and actions, show all brings the rest back, '
      'and the typed text stays', (tester) async {
    await _open(tester);
    await tester.enterText(_key('send-text'), 'half a message');
    await tester.tap(_key('sheet-more'));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('effort-high')), findsOne);
    expect(find.byKey(const ValueKey('action-stop')), findsOne);
    expect(tester.testTextInput.isVisible, isTrue); // focus kept
    await tester.tap(_key('sheet-show-all'));
    await tester.pumpAndSettle();
    expect(find.text('do it'), findsOne);
    expect(_key('sheet-needs'), findsOne);
    expect(find.byKey(const ValueKey('tool-t1')), findsOne);
    expect(find.text('half a message'), findsOne);
  });

  testWidgets('a refused send shows its glyph in the row', (tester) async {
    final relay = await _open(tester);
    relay.outcomes['task_send'] = const RelayFailed(
      code: 'offline',
      error: 'no network',
      retry: true,
    );
    await tester.enterText(_key('send-text'), 'hi');
    await tester.tap(find.byKey(const ValueKey('action-send')));
    await tester.pumpAndSettle();
    expect(
      tester.getCenter(_key('sheet-failure')).dy,
      moreOrLessEquals(tester.getCenter(_key('send-text')).dy, epsilon: 1),
    );
    expect(find.text('hi'), findsOne);
    final sheet = find.byType(CardSheet); // the board under it says so too
    expect(
      find.descendant(of: sheet, matching: find.text('no network')),
      findsOne, // why, in words, without a tap
    );
  });

  testWidgets('a detail that never came keeps the full form', (tester) async {
    await _open(
      tester,
      detail: const RelayFailed(code: 'timeout', error: 'late', retry: true),
    );
    expect(_key('sheet-needs'), findsOne);
    expect(_key('sheet-failure'), findsOne);
    expect(find.byKey(const ValueKey('action-stop')), findsOne);
  });

  testWidgets('a page of tool rows only reads on to a reply and says the turn '
      'runs', (tester) async {
    pixel6a(tester);
    Json page(List<Json> entries, {bool more = false}) => {
      ...pageJson('s1', entries),
      'more': more,
      'running': true,
    };
    final relay = FakeRelay();
    relay.scripts['session_transcript'] = [
      RelayOk(page([entryJson('tool', text: 'ls', id: 't1')], more: true)),
      RelayOk(page([entryJson('reply', text: 'the older words')])),
    ];
    final feed = TranscriptFeed('s1', relay.send);
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: TranscriptView(feed: feed, all: false)),
      ),
    );
    await feed.open();
    for (var i = 0; i < 4; i++) {
      await tester.pump();
    }
    expect(find.text('the older words'), findsOne);
    expect(_key('transcript-working'), findsOne);
    expect(find.textContaining('Claude is working'), findsOne);
    expect(find.byKey(const ValueKey('tool-t1')), findsNothing);
    feed.dispose();
  });

  testWidgets('a session without a word of Claude is not blank', (
    tester,
  ) async {
    pixel6a(tester);
    final relay = FakeRelay()
      ..outcomes['session_transcript'] = RelayOk(
        pageJson('s1', [entryJson('prompt', text: 'only mine')]),
      );
    final feed = TranscriptFeed('s1', relay.send);
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: TranscriptView(feed: feed, all: false)),
      ),
    );
    await feed.open();
    await tester.pump();
    expect(find.text('only mine'), findsOne);
    feed.dispose();
  });
}

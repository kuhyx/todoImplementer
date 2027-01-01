import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/sessions_feed.dart';
import 'package:todo_implementer/ui/sessions/transcript_view.dart';

import '../support/fakes.dart';
import '../support/session_fakes.dart';

/// kuhy, 2026-12-16: "it usually does NOT show what I send if claude is in
/// the middle of thinking or executing something". Claude Code takes a
/// message typed mid-turn in only at its next step, so the sheet shows it
/// as sent until the prompt holding it is read.
void main() {
  const id = 'aaaaaaaa-0000-4000-8000-000000000001';
  RelayOk page(List<Map<String, Object?>> entries, {int end = 100}) =>
      RelayOk(pageJson(id, entries, end: end, running: true));

  test('the sent key is the longest stretch outside image tags, cut', () {
    expect(sentKey('[Image #1] look   at\nthis [Image #2] x'), 'look at this');
    expect(sentKey('y' * 500), 'y' * kSentMatchChars);
    expect(sentKey('[Image #1]'), '');
  });

  test('a sent message waits until a newly read prompt holds it; one prompt '
      'takes one copy', () async {
    final relay = FakeRelay()
      ..outcomes['session_transcript'] = page(const [], end: 120);
    relay.scripts['session_transcript'] = [
      page([entryJson('prompt', text: 'again')]),
      page([entryJson('reply', text: 'working')], end: 110),
      page([
        entryJson('prompt', text: '<pasted_content id="b">\nagain\n</x>'),
      ], end: 120),
    ];
    final feed = TranscriptFeed(
      id,
      relay.send,
      every: const Duration(milliseconds: 5),
    );
    await feed.open();
    feed
      ..follow(text: '  ')
      ..follow(text: 'again')
      ..follow(text: 'again');
    expect(feed.sent, ['again', 'again']); // the prompt read before stays
    // Until the later reads come in, however slow the PC is right now.
    for (var i = 0; i < 1000 && feed.sent.length > 1; i++) {
      await Future<void>.delayed(const Duration(milliseconds: 5));
    }
    await Future<void>.delayed(const Duration(milliseconds: 60));
    expect(feed.sent, ['again']); // and no later read takes the second copy
    feed.dispose();
  });

  group('f5c8036b: a sheet opened again', () {
    FakeRelay reads(List<RelayOk> pages) => FakeRelay()
      ..outcomes['session_transcript'] = pages.last
      ..scripts['session_transcript'] = pages;

    Future<void> sendAndClose({bool late = false}) async {
      final feed = TranscriptFeed(id, reads([page(const [])]).send);
      await feed.open();
      if (late) feed.dispose();
      feed.follow(text: 'again');
      if (!late) feed.dispose();
    }

    test('still shows a message claude has not taken in, and an older prompt '
        'with the same words does not take it off', () async {
      for (final late in [false, true]) {
        keptSent.clear();
        await sendAndClose(late: late);
        final relay = reads([
          page([entryJson('prompt', text: 'again')]),
          page(const []),
        ]);
        final feed = TranscriptFeed(id, relay.send);
        await feed.open();
        expect(feed.sent, ['again']);
        expect(relay.sent.last.$2['after'], 100); // read from the send on
        feed.dispose();
      }
    });

    test('drops one taken in meanwhile, even pages back', () async {
      await sendAndClose();
      final relay = reads([
        page([entryJson('reply', text: 'long after')], end: 900),
        page([entryJson('prompt', text: 'again')], end: 900),
      ]);
      final feed = TranscriptFeed(id, relay.send);
      await feed.open();
      expect(feed.sent, isEmpty);
      expect(keptSent, isEmpty);
      feed.dispose();
    });

    test('drops one once claude does nothing any more', () async {
      final long = DateTime.now().subtract(kSentGrace * 2);
      keptSent[id] = (texts: ['/compact'], from: 100, at: long);
      final relay = reads([RelayOk(pageJson(id, const [], end: 200))]);
      final feed = TranscriptFeed(id, relay.send);
      await feed.open();
      expect(feed.sent, isEmpty);
      expect(keptSent, isEmpty);
      feed.dispose();
    });
  });

  testWidgets('the sheet shows it last with the sent glyph, until it is read '
      'as a prompt', (tester) async {
    pixel6a(tester);
    final relay = FakeRelay()
      ..outcomes['session_transcript'] = page(const [], end: 120);
    relay.scripts['session_transcript'] = [
      page([entryJson('prompt', text: 'build it')]),
      page([entryJson('reply', text: 'working')], end: 110),
      page([
        entryJson('prompt', text: '/tmp/a.png also make a mobile app'),
      ], end: 120),
    ];
    final feed = TranscriptFeed(id, relay.send);
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: TranscriptView(feed: feed)),
      ),
    );
    await feed.open();
    feed.follow(text: '[Image #1] also make\na mobile app');
    await tester.pump();
    expect(find.byKey(const ValueKey('transcript-sent-0')), findsOneWidget);
    expect(find.bySemanticsLabel(spokenSent), findsOneWidget);
    expect(find.text('[Image #1] also make a mobile app'), findsOneWidget);
    await tester.pump(const Duration(seconds: 3)); // the reply: still waiting
    await tester.pump();
    expect(find.byKey(const ValueKey('transcript-sent-0')), findsOneWidget);
    await tester.pump(const Duration(seconds: 3)); // the prompt holding it
    await tester.pump();
    expect(find.byKey(const ValueKey('transcript-sent-0')), findsNothing);
    expect(find.text('/tmp/a.png also make a mobile app'), findsOneWidget);
    feed.dispose();
  });

  testWidgets('offline, a sent message still shows', (tester) async {
    pixel6a(tester);
    final feed = TranscriptFeed(
      id,
      (kind, body, {timeout, rid}) async =>
          const RelayFailed(code: 'offline', error: 'no network', retry: true),
    );
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: TranscriptView(feed: feed)),
      ),
    );
    feed.follow(text: 'sent before the drop');
    await feed.open();
    await tester.pump();
    expect(find.byKey(const ValueKey('transcript-sent-0')), findsOneWidget);
    feed.dispose();
  });
}

const spokenSent = 'sent: Claude takes it in at its next step';

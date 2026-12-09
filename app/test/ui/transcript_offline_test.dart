import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/sessions_feed.dart';
import 'package:todo_implementer/ui/sessions/transcript_view.dart';

import '../support/fakes.dart';

/// c519e970-2 C18: a sheet opened offline cannot read its transcript, yet
/// the prompt queued for the next sync shows as unsent, and the failure
/// glyph tells why on a tap.
void main() {
  Future<TranscriptFeed> pump(WidgetTester tester, List<String> unsent) async {
    pixel6a(tester);
    final feed = TranscriptFeed(
      'aaaaaaaa-0000-4000-8000-000000000001',
      (kind, body, {timeout, rid}) async =>
          const RelayFailed(code: 'offline', error: 'no network', retry: true),
    );
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: TranscriptView(feed: feed, unsent: unsent),
        ),
      ),
    );
    await feed.open();
    await tester.pump();
    return feed;
  }

  testWidgets('an unread transcript still shows the unsent prompt', (
    tester,
  ) async {
    final feed = await pump(tester, ['say hi offline']);
    expect(find.byKey(const Key('transcript-failure')), findsOneWidget);
    expect(find.byKey(const ValueKey('transcript-unsent-0')), findsOneWidget);
    expect(find.text('say hi offline'), findsOneWidget);

    await tester.tap(find.byKey(const Key('transcript-failure')));
    await tester.pump(const Duration(milliseconds: 300));
    expect(find.text('no network'), findsOneWidget);
    feed.dispose();
  });

  testWidgets('with nothing queued only the glyph shows', (tester) async {
    final feed = await pump(tester, const []);
    expect(find.byKey(const Key('transcript-failure')), findsOneWidget);
    expect(find.byKey(const ValueKey('transcript-unsent-0')), findsNothing);
    feed.dispose();
  });
}

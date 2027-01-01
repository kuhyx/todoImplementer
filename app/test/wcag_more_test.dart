/// The rest of the screens against WCAG 2.2 level AAA: sign-in and the gate,
/// the shell's pages, every usage view, pickers, menus and the logs.
library;

import 'package:crdt_sync_flutter/crdt_sync_flutter.dart'
    show E2ePassphraseButton;
import 'package:design_system/design_system.dart';
import 'package:design_system/testing.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:rtdb_relay/rtdb_relay.dart' show SignInOutcome;
import 'package:todo_implementer/config/firebase_config.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/model/usage/route.dart';
import 'package:todo_implementer/shell/app.dart';
import 'package:todo_implementer/shell/shell.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/services.dart';
import 'package:todo_implementer/sync/sessions_feed.dart';
import 'package:todo_implementer/ui/board/board_page.dart';
import 'package:todo_implementer/ui/board/board_header.dart';
import 'package:todo_implementer/ui/load_progress.dart';
import 'package:todo_implementer/ui/sessions/transcript_view.dart';
import 'package:todo_implementer/ui/usage/usage_page.dart';

import 'support/fakes.dart';
import 'support/detail_harness.dart';
import 'support/gate_fakes.dart';
import 'support/session_fakes.dart';
import 'support/usage_fakes.dart';
import 'support/usage_panels.dart';

Widget _app(Widget home) => MaterialApp(
  theme: buildLightTheme(),
  darkTheme: buildDarkTheme(),
  home: home,
);

Future<void> _tap(WidgetTester tester, Finder f) async {
  await tester.tap(f);
  await settle(tester);
}

Future<void> _shell(WidgetTester tester, AppServices services) async {
  pixel6a(tester);
  await tester.pumpWidget(TodoImplementerApp(services: Future.value(services)));
  await settle(tester);
}

void main() {
  testWidgets('gate: not configured', (tester) async {
    await _shell(
      tester,
      gateServices(
        config: const FirebaseConfig(
          apiKey: '',
          databaseUrl: '',
          syncUid: '',
          serverClientId: '',
        ),
      ),
    );
    await expectWcagAaa(tester);
  });

  testWidgets('gate: sign in and its errors', (tester) async {
    final auth = FakeAuth()..signIn = SignInOutcome.cancelled;
    await _shell(tester, gateServices(auth: auth));
    await expectWcagAaa(tester);
    await _tap(tester, find.byKey(const Key('sign-in')));
    await expectWcagAaa(tester);
    auth.signIn = StateError('wrong account');
    await _tap(tester, find.byKey(const Key('sign-in')));
    await expectWcagAaa(tester);
  });

  testWidgets('gate: locked, passphrase dialog', (tester) async {
    await _shell(
      tester,
      gateServices(
        auth: FakeAuth()..session = true,
        gate: FakeGate()..answers.add(false),
      ),
    );
    await expectWcagAaa(tester);
    await _tap(tester, find.byType(E2ePassphraseButton));
    await expectWcagAaa(tester);
  });

  testWidgets('shell: every page', (tester) async {
    await _shell(
      tester,
      gateServices(auth: FakeAuth()..session = true, sessions: true),
    );
    for (final page in shellPages) {
      await _tap(tester, find.byKey(ValueKey('nav-${page.key}')));
      await expectWcagAaa(tester);
    }
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('usage: every view', (tester) async {
    pixel6a(tester);
    final relay = FakeUsageRelay()
      ..answers.addAll({...cannedUsage(), ...morePanels()});
    await tester.pumpWidget(_app(Scaffold(body: UsagePage(relay: relay))));
    await settle(tester);
    for (final view in UsageView.values) {
      final tab = find.byKey(ValueKey('usage-tab-${view.name}'));
      if (tab.evaluate().isEmpty) {
        debugPrint('MISSING ${view.name}');
        continue;
      }
      await tester.ensureVisible(tab);
      await _tap(tester, tab);
      await expectWcagAaa(tester);
      // The view's further pages: its lists and tables.
      final pages = find.byType(PageView);
      if (pages.evaluate().isEmpty) continue;
      final count = tester
          .widget<PageView>(pages.first)
          .childrenDelegate
          .estimatedChildCount!;
      for (var i = 1; i < count; i++) {
        await tester.drag(pages.first, const Offset(-500, 0));
        await settle(tester);
        await expectWcagAaa(tester);
      }
    }
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('usage: date picker', (tester) async {
    pixel6a(tester);
    final relay = FakeUsageRelay()..answers.addAll(cannedUsage());
    await tester.pumpWidget(_app(Scaffold(body: UsagePage(relay: relay))));
    await settle(tester);
    await _tap(tester, find.byKey(const ValueKey('usage-filters')));
    await _tap(tester, find.byKey(const ValueKey('date-from')));
    await expectWcagAaa(tester);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('board: menus', (tester) async {
    pixel6a(tester);
    final relay = FakeRelay();
    await tester.pumpWidget(_app(Scaffold(body: BoardPage(relay: relay))));
    relay.push(boardJson([card('b1')]));
    await settle(tester);
    final menus = find.byWidgetPredicate((w) => w is PopupMenuButton);
    expect(menus, findsWidgets);
    for (var i = 0; i < menus.evaluate().length; i++) {
      await _tap(tester, menus.at(i));
      await expectWcagAaa(tester);
      await tester.tapAt(const Offset(5, 500));
      await settle(tester);
    }
  });

  testWidgets('load progress: waiting, slow, log', (tester) async {
    pixel6a(tester);
    var now = DateTime(2026, 12, 29);
    final load = LoadSteps(clock: () => now);
    final track = load.track(Steps.phoneRequest)
      ..at(LoadStep.write)
      ..retry = () {}
      ..cancel = () {};
    await tester.pumpWidget(
      _app(Scaffold(body: Center(child: LoadProgress(load)))),
    );
    now = now.add(const Duration(seconds: 20));
    await tester.pump(const Duration(seconds: 1));
    await expectWcagAaa(tester);
    await _tap(tester, find.byType(AppTap).first);
    await expectWcagAaa(tester);
    track.done();
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('board: usage gauges and their sheet', (tester) async {
    pixel6a(tester);
    Json window(double used) => {
      'utilization': used,
      'resets_at': 1795160000,
      'status': 'allowed',
    };
    await tester.pumpWidget(
      _app(
        Scaffold(
          body: StatusStrip(
            board: Board.fromJson(boardJson(const [])),
            usage: {'five_hour': window(0.12), 'seven_day': window(0.93)},
            errors: 2,
            onCredits: (_) {},
            onOverride: (_, _, _) {},
            onRefresh: () {},
            onCopyErrors: () {},
          ),
        ),
      ),
    );
    await settle(tester);
    await expectWcagAaa(tester);
    await _tap(tester, find.byKey(const Key('gauge-plan')));
    await expectWcagAaa(tester);
  });

  testWidgets('transcript: unread, with an unsent prompt', (tester) async {
    pixel6a(tester);
    final feed = TranscriptFeed(
      'aaaaaaaa-0000-4000-8000-000000000001',
      (kind, body, {timeout, rid}) async =>
          const RelayFailed(code: 'offline', error: 'no network', retry: true),
    );
    await tester.pumpWidget(
      _app(
        Scaffold(
          body: TranscriptView(feed: feed, unsent: ['say hi']),
        ),
      ),
    );
    await feed.open();
    await tester.pump();
    await expectWcagAaa(tester);
    feed.dispose();
  });

  testWidgets('transcript: a read one', (tester) async {
    pixel6a(tester);
    const id = 'aaaaaaaa-0000-4000-8000-000000000001';
    final relay = FakeRelay()
      ..outcomes['session_transcript'] = RelayOk(
        pageJson(id, [
          entryJson('prompt', text: 'Fix the door'),
          entryJson('reply', text: 'Working on it, see `lib/a.dart`'),
        ], more: true),
      );
    final feed = TranscriptFeed(id, relay.send);
    await tester.pumpWidget(_app(Scaffold(body: TranscriptView(feed: feed))));
    await feed.open();
    await settle(tester);
    await expectWcagAaa(tester);
    await tester.pumpWidget(const SizedBox());
    feed.dispose();
  });
}

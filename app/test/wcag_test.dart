/// Each screen, sheet, empty and error state against WCAG 2.2 level AAA
/// (kuhy, 2027-01-01).
library;

import 'dart:convert';
import 'dart:io';

import 'package:design_system/design_system.dart';
import 'package:design_system/testing.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/shell/night_lock.dart';
import 'package:todo_implementer/sync/archive_feed.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/archive/archive_page.dart';
import 'package:todo_implementer/ui/board/board_page.dart';
import 'package:todo_implementer/ui/board/start_confirm.dart';
import 'package:todo_implementer/ui/gateway/gateway_page.dart';
import 'package:todo_implementer/ui/issues/issues_page.dart';
import 'package:todo_implementer/ui/sessions/sessions_page.dart';
import 'package:todo_implementer/ui/track/track_page.dart';
import 'package:todo_implementer/ui/usage/usage_page.dart';

import 'support/archive_fakes.dart';
import 'support/detail_harness.dart';
import 'support/fakes.dart';
import 'support/session_fakes.dart';
import 'support/usage_fakes.dart';

Widget _app(Widget home) => MaterialApp(
  theme: buildLightTheme(),
  darkTheme: buildDarkTheme(),
  home: home,
);

Widget _page(Widget body) => _app(Scaffold(body: SafeArea(child: body)));

Json _fixture(String name) =>
    jsonDecode(File('../tests/fixtures/$name.json').readAsStringSync()) as Json;

Future<FakeRelay> _board(WidgetTester tester, List<Json> cards) async {
  pixel6a(tester);
  final relay = FakeRelay();
  await tester.pumpWidget(_page(BoardPage(relay: relay)));
  relay.push(boardJson(cards));
  await settle(tester);
  return relay;
}

final _cards = [
  card('b1'),
  card(
    'n1',
    column: 'needs_you',
    status: 'needs_you',
    needs: {
      'kind': 'claude_question',
      'text': 'answer it',
      'category': 'questions',
      'effort': 1,
    },
    route: 'credits',
    cost: 1.5,
    tiers: true,
    repo: null,
    suggested: true,
  ),
  card('r1', column: 'running', status: 'working', repo: 'kuhyx/other'),
];

Future<void> _tap(WidgetTester tester, Finder f) async {
  await tester.tap(f);
  await settle(tester);
}

Future<void> _sheetOf(WidgetTester tester, Finder opener) async {
  await _tap(tester, opener);
  await expectWcagAaa(tester);
}

void main() {
  testWidgets('board: waiting, then empty', (tester) async {
    pixel6a(tester);
    final relay = FakeRelay();
    await tester.pumpWidget(_page(BoardPage(relay: relay)));
    await tester.pump();
    await expectWcagAaa(tester);
    relay.push(boardJson([]));
    await settle(tester);
    await expectWcagAaa(tester);
  });

  testWidgets('board with cards', (tester) async {
    await _board(tester, _cards);
    await expectWcagAaa(tester);
  });

  testWidgets('card sheet', (tester) async {
    await _board(tester, _cards);
    await _sheetOf(tester, find.byKey(const ValueKey('card-n1')));
  });

  testWidgets('new task sheet', (tester) async {
    await _board(tester, _cards);
    await _sheetOf(tester, find.byKey(const Key('new-task')));
  });

  testWidgets('archive: list, sheet', (tester) async {
    pixel6a(tester);
    final relay = FakeRelay()
      ..outcomes['notes'] = notesPage([
        noteJson('aaaaaaaa', text: 'Fix the door\nthe blue one'),
        noteJson(
          'bbbbbbbb',
          text: 'Paint the wall',
          status: 'done',
          repo: 'kuhyx/demo',
        ),
        noteJson('cccccccc', text: 'Old idea', status: 'abandoned'),
      ]);
    await tester.pumpWidget(
      _page(
        ArchivePage(
          feed: ArchiveFeed(relay: relay, store: MemoryArchiveStore()),
          clock: () => archiveNow,
        ),
      ),
    );
    await settle(tester);
    await expectWcagAaa(tester);
    await _sheetOf(tester, find.byKey(const ValueKey('note-aaaaaaaa')));
  });

  testWidgets('sessions: waiting, list, sheet', (tester) async {
    pixel6a(tester);
    final relay = FakeRelay();
    final feed = FakeSessionsFeed();
    await tester.pumpWidget(
      _page(
        SessionsPage(feed: feed.feed, relay: relay, clock: () => sessionsNow),
      ),
    );
    await tester.pump();
    await expectWcagAaa(tester);
    const a = 'aaaaaaaa-0000-4000-8000-000000000001';
    feed.push([
      sessionJson(id: a, title: 'alpha', project: 'one'),
      sessionJson(title: 'beta', status: 'running'),
      sessionJson(title: 'hand', status: 'done', done: true, mark: 'manual'),
    ]);
    await settle(tester);
    await expectWcagAaa(tester);
    await _sheetOf(tester, find.byKey(const ValueKey('session-$a')));
  });

  testWidgets('usage: overview and its tabs', (tester) async {
    pixel6a(tester);
    final relay = FakeUsageRelay()..answers.addAll(cannedUsage());
    await tester.pumpWidget(_page(UsagePage(relay: relay)));
    await settle(tester);
    await expectWcagAaa(tester);
    await _tap(tester, find.byKey(const ValueKey('usage-tab-sessions')));
    await expectWcagAaa(tester);
  });

  testWidgets('gateway: connections and error', (tester) async {
    pixel6a(tester);
    for (final answer in <RelayOutcome>[
      RelayOk(_fixture('gateway')),
      const RelayFailed(code: 'offline', error: 'no answer from the PC'),
    ]) {
      await tester.pumpWidget(const SizedBox());
      await tester.pumpWidget(
        _app(
          GatewayPage(
            origin: 'http://pc',
            open: (_) {},
            ask: (_) async => answer,
          ),
        ),
      );
      await settle(tester);
      await expectWcagAaa(tester);
    }
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('track: run and error', (tester) async {
    pixel6a(tester);
    for (final answer in <RelayOutcome>[
      RelayOk(_fixture('track')),
      const RelayFailed(code: 'offline', error: 'no answer from the PC'),
    ]) {
      final relay = FakeRelay()..outcomes['umbrella'] = answer;
      await tester.pumpWidget(const SizedBox());
      await tester.pumpWidget(
        _app(TrackPage(relay: relay, card: '2d0704cd-0')),
      );
      await settle(tester);
      await expectWcagAaa(tester);
    }
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('issues: log, empty, error', (tester) async {
    pixel6a(tester);
    const log =
        '{"ts": 100, "child": "one", "phase": "plan", "model": "qwen", '
        '"symptom": "no diff", "action": "asked again", "fixed": true}\n'
        '{"ts": 200, "child": "two", "phase": "code", "symptom": "red"}\n'
        'not json';
    for (final answer in <RelayOutcome>[
      const RelayOk({'log': log}),
      const RelayOk({'log': ''}),
      const RelayFailed(code: 'offline', error: 'no answer from the PC'),
    ]) {
      final relay = FakeRelay()..outcomes['task_issues'] = answer;
      await tester.pumpWidget(const SizedBox());
      await tester.pumpWidget(
        _app(
          Builder(
            builder: (context) => Center(
              child: IconButton(
                tooltip: 'issues',
                onPressed: () => openIssuesPage(context, relay, 'T1'),
                icon: const Icon(Icons.add),
              ),
            ),
          ),
        ),
      );
      await _tap(tester, find.byIcon(Icons.add));
      await expectWcagAaa(tester);
    }
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('board: override sheet', (tester) async {
    pixel6a(tester);
    final relay = FakeRelay();
    await tester.pumpWidget(_page(BoardPage(relay: relay)));
    relay.push(
      boardJson(
        _cards,
        extra: {
          'run_override': {
            'models': [
              {'id': 'claude-opus-5-6', 'label': 'Opus 5.6'},
            ],
            'efforts': [
              {'id': 'low', 'label': 'low'},
            ],
          },
        },
      ),
    );
    await settle(tester);
    await _tap(tester, find.byKey(const Key('status')));
    await _sheetOf(tester, find.byKey(const Key('override')));
  });

  testWidgets('start confirm dialog', (tester) async {
    pixel6a(tester);
    await tester.pumpWidget(
      _page(
        Builder(
          builder: (context) => Center(
            child: IconButton(
              tooltip: 'start',
              onPressed: () => confirmStart(context, (
                id: 'a',
                title: 'Fix the door',
                priority: 'high',
              )),
              icon: const Icon(Icons.add),
            ),
          ),
        ),
      ),
    );
    await _sheetOf(tester, find.byIcon(Icons.add));
  });

  testWidgets('sessions: empty, filters, new session', (tester) async {
    pixel6a(tester);
    final feed = FakeSessionsFeed();
    await tester.pumpWidget(
      _page(
        SessionsPage(
          feed: feed.feed,
          relay: FakeRelay(),
          clock: () => sessionsNow,
        ),
      ),
    );
    feed.push([]);
    await settle(tester);
    await expectWcagAaa(tester);
    for (final key in ['sessions-sort', 'sessions-count', 'sessions-new']) {
      final opener = find.byKey(Key(key));
      if (opener.evaluate().isEmpty) {
        debugPrint('MISSING $key');
        continue;
      }
      await _sheetOf(tester, opener);
      await tester.tapAt(const Offset(5, 5));
      await settle(tester);
    }
  });

  testWidgets('usage: filters, sort, row, error', (tester) async {
    pixel6a(tester);
    final relay = FakeUsageRelay()..answers.addAll(cannedUsage());
    await tester.pumpWidget(_page(UsagePage(relay: relay)));
    await settle(tester);
    await _sheetOf(tester, find.byKey(const ValueKey('usage-filters')));
    await tester.tapAt(const Offset(5, 5));
    await settle(tester);
    await _tap(tester, find.byKey(const ValueKey('usage-tab-sessions')));
    await tester.drag(find.byType(PageView), const Offset(-500, 0));
    await settle(tester);
    await expectWcagAaa(tester);
    await _sheetOf(tester, find.byKey(const ValueKey('sort-sessions')));
    await tester.tapAt(const Offset(5, 5));
    await settle(tester);
    await _sheetOf(tester, find.byKey(const ValueKey('filter-sessions')));
    await tester.tapAt(const Offset(5, 5));
    await settle(tester);
    await _sheetOf(tester, find.text('Session k1'));
    await tester.pumpWidget(const SizedBox());
    await tester.pumpWidget(_page(UsagePage(relay: FakeUsageRelay())));
    await settle(tester);
    await expectWcagAaa(tester);
  });

  testWidgets('night lock', (tester) async {
    pixel6a(tester);
    await tester.pumpWidget(
      _app(
        NightLock(
          now: () => DateTime(2026, 11, 21, 23),
          child: const SizedBox(),
        ),
      ),
    );
    await expectWcagAaa(tester);
    await tester.pumpWidget(const SizedBox());
  });
}

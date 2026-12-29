// His own Claude Code sessions on the phone board (DOCS-term.md, "His own
// sessions"): each sits in its column in the picked sort, and a tap opens it
// on the Sessions page, where Send, New session, Move to board and Delete
// live.
import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/board_view.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/model/sessions.dart';
import 'package:todo_implementer/shell/shell.dart';
import 'package:todo_implementer/ui/board/board_page.dart';
import 'package:todo_implementer/ui/board/session_card_tile.dart';
import 'package:todo_implementer/ui/sessions/sessions_page.dart';

import '../support/fakes.dart';
import '../support/session_fakes.dart';

const _id = 'aaaaaaaa-0000-4000-8000-000000000001';

Json _session({
  String column = 'needs_you',
  String kind = 'needs',
  String? device,
}) => {
  'attach_command': null,
  'column': column,
  'current': 'All pushed.',
  'cwd': '/home/kuhy/src/one',
  'id': _id,
  'kind': kind,
  'model': null,
  'open_reason': null,
  'project': 'one',
  'resume_command': 'claude --resume $_id',
  'send_reason': null,
  'terminal': 'Terminator',
  'device': device,
  'title': 'alpha',
  'updated': 1,
};

Json _board() => boardJson(
  [card('r1', column: 'running', status: 'working', repo: 'kuhyx/other')],
  extra: {
    'sessions': [_session()],
  },
);

Finder _sessionCard() => find.byKey(const ValueKey('session-card-$_id'));

void main() {
  testWidgets('a session of another device shows it, not a terminal', (
    tester,
  ) async {
    Future<void> show(String? device) => tester.pumpWidget(
      MaterialApp(
        home: SessionCardTile(
          session: BoardSession.fromJson(_session(device: device)),
          onOpen: () {},
        ),
      ),
    );
    await show('laptop kuchynet');
    expect(find.byIcon(Icons.laptop), findsOneWidget);
    expect(find.byTooltip('laptop kuchynet'), findsOneWidget);
    expect(find.byIcon(Icons.terminal), findsNothing);
    await show('phone');
    expect(find.byIcon(Icons.smartphone), findsOneWidget);
    await show(null);
    expect(find.byIcon(Icons.terminal), findsOneWidget);
  });

  test('a repo filter hides it (it has no note); search reads its words', () {
    final board = Board.fromJson(_board());
    List<BoardSession> needs(ViewState s) => buildView(
      board,
      s,
    ).firstWhere((v) => v.column.id == 'needs_you').sessions;
    expect(needs(const ViewState()).map((x) => x.id), [_id]);
    expect(needs(const ViewState(repo: 'kuhyx/other')), isEmpty);
    expect(needs(const ViewState(query: 'pushed')), hasLength(1));
    expect(needs(const ViewState(query: 'pusehd')), hasLength(1));
    // Never empty: with no such words, the closest one stays.
    expect(needs(const ViewState(query: 'zzz')), hasLength(1));
    expect(
      activeColumn(buildView(board, const ViewState()), const ViewState()),
      'needs_you',
    );
  });

  testWidgets('one that needs him says what for, one that is done does not', (
    tester,
  ) async {
    const asks = 'May it run this? It picks No after 2 minutes:\nrm -f x/*';
    Future<void> show(String kind) => tester.pumpWidget(
      MaterialApp(
        home: Center(
          child: SizedBox.square(
            dimension: 170, // a phone's tile
            child: SessionCardTile(
              session: BoardSession.fromJson({
                ..._session(kind: kind),
                'title': 'A title that is long enough to take three lines here',
                'current': '$asks ${'and more ' * 40}',
              }),
              onOpen: () {},
            ),
          ),
        ),
      ),
    );
    await show('needs');
    expect(find.textContaining('rm -f x/*'), findsOneWidget);
    expect(tester.takeException(), isNull); // it fits the tile
    await show('finished');
    expect(find.byKey(const Key('session-asks')), findsNothing);
  });

  testWidgets('a session card sits in its column; a tap asks to open it', (
    tester,
  ) async {
    pixel6a(tester);
    final relay = FakeRelay();
    final opened = <String>[];
    await tester.pumpWidget(
      MaterialApp(
        theme: buildDarkTheme(),
        home: Scaffold(
          body: SafeArea(
            child: BoardPage(relay: relay, onSession: opened.add),
          ),
        ),
      ),
    );
    relay.push(_board());
    await tester.pumpAndSettle();
    // Needs you has only the session, and still opens first.
    expect(_sessionCard(), findsOneWidget);
    expect(find.byKey(const ValueKey('session-kind-needs')), findsOneWidget);
    expect(find.text('alpha'), findsOneWidget);
    await tester.tap(_sessionCard());
    expect(opened, [_id]);
    await tester.tap(find.byKey(const ValueKey('col-running')));
    await tester.pumpAndSettle();
    // What waits stays above what runs.
    final running = find.byKey(const ValueKey('card-r1'));
    expect(
      tester.getBottomLeft(_sessionCard()).dy,
      lessThan(tester.getTopLeft(running).dy),
    );
    await tester.tap(find.byKey(const ValueKey('col-done')));
    await tester.pumpAndSettle();
    expect(_sessionCard(), findsNothing);
  });

  testWidgets('tapping it turns to the Sessions page and opens its sheet', (
    tester,
  ) async {
    pixel6a(tester);
    final relay = FakeRelay();
    final feed = FakeSessionsFeed();
    final jump = ValueNotifier<String?>(null);
    addTearDown(jump.dispose);
    await tester.pumpWidget(
      MaterialApp(
        theme: buildDarkTheme(),
        home: Shell(
          jump: jump,
          board: BoardPage(relay: relay, onSession: (id) => jump.value = id),
          sessions: SessionsPage(
            feed: feed.feed,
            relay: relay,
            clock: () => sessionsNow,
            jump: jump,
          ),
        ),
      ),
    );
    relay.push(_board());
    await tester.pumpAndSettle();
    await tester.tap(_sessionCard());
    await tester.pump();
    // The Sessions page is built now and waits for its list.
    expect(find.byKey(const ValueKey('sessions')), findsOneWidget);
    feed.push([sessionJson(id: _id, title: 'alpha', project: 'one')]);
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('sheet-$_id')), findsOneWidget);
    expect(jump.value, isNull);
  });

  testWidgets('behind another tab the sessions page takes no list', (
    tester,
  ) async {
    final relay = FakeRelay();
    var paused = 0;
    var resumed = 0;
    final out = StreamController<SessionList>(
      onPause: () => paused++,
      onResume: () => resumed++,
    );
    await tester.pumpWidget(
      MaterialApp(
        theme: buildDarkTheme(),
        home: Shell(
          initial: 'sessions',
          board: BoardPage(relay: relay),
          sessions: SessionsPage(
            feed: () => out.stream,
            relay: relay,
            clock: () => sessionsNow,
          ),
        ),
      ),
    );
    await tester.pump();
    expect((paused, resumed), (0, 0));
    await tester.tap(find.byKey(const ValueKey('nav-board')));
    await tester.pump();
    expect((paused, resumed), (1, 0));
    await tester.tap(find.byKey(const ValueKey('nav-sessions')));
    await tester.pump();
    expect((paused, resumed), (1, 1));
  });
}

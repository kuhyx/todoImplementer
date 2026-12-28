// c7a42fa0-0: the PC page raises a browser notification when a card asks,
// finishes or fails, also while its tab is hidden; a click opens the card.
import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/notify/desk_alerts_base.dart';
import 'package:todo_implementer/notify/desk_notes.dart';
import 'package:todo_implementer/shell/app.dart';
import 'package:todo_implementer/sync/http_relay.dart';
import 'package:todo_implementer/sync/page_address.dart';
import 'package:todo_implementer/sync/page_env_base.dart';
import 'package:todo_implementer/sync/services.dart';
import 'package:todo_implementer/ui/board/notes_banner.dart';

import '../support/fake_bar.dart';
import '../support/fakes.dart';

class _Browser implements DeskAlerts {
  new([this.permission = AlertPermission.granted]);

  @override
  AlertPermission permission;

  /// What he answers.
  AlertPermission answer = AlertPermission.granted;

  @override
  bool watched = false;

  /// Whether it can draw what it shows.
  bool draws = true;

  final List<({String tag, String title, String body, VoidCallback onTap})>
  shown = [];

  @override
  Future<void> ask() async => permission = answer;

  @override
  void show({
    required String tag,
    required String title,
    required String body,
    required VoidCallback onTap,
    required VoidCallback onFail,
  }) => draws
      ? shown.add((tag: tag, title: title, body: body, onTap: onTap))
      : onFail();
}

/// The served page over a board a test changes.
class _Page {
  new(this.browser);

  final _Browser browser;
  final FakeBar bar = FakeBar();
  late final PageAddress address = PageAddress(bar);
  List<Json> tasks = [];
  List<Json> sessions = [];
  int reads = 0;

  late final AppServices services = AppServices.page(
    const PageEnv(csrf: 't', build: 'b1'),
    alerts: browser,
    base: Uri.parse('http://127.0.0.1:8786/'),
    client: MockClient((r) async {
      final board = r.url.path == '/api/board';
      if (board) reads++;
      return http.Response(
        jsonEncode(
          board ? boardJson(tasks, extra: {'sessions': sessions}) : {},
        ),
        200,
        headers: {'content-type': 'application/json; charset=utf-8'},
      );
    }),
  );

  HttpRelay get relay => services.relay as HttpRelay;

  Future<void> open(WidgetTester tester) async {
    await tester.pumpWidget(
      TodoImplementerApp(
        services: Future.value(services),
        address: address,
        nightLock: false,
      ),
    );
    for (var i = 0; i < 6; i++) {
      await tester.pump(const Duration(milliseconds: 200));
    }
  }

  Future<void> next(WidgetTester tester, [Duration? wait]) async {
    await tester.pump(wait ?? kPollBoard);
    await tester.pump();
  }

  Future<void> close(WidgetTester tester) async {
    await tester.pumpWidget(const SizedBox());
    relay.hidden.value = true;
    relay.boardAway = false;
    services.notes?.stop();
    await tester.pump(const Duration(seconds: 30));
  }
}

Json _asks(String id, {String category = 'questions', String kind = 'q'}) =>
    card(
      id,
      column: 'needs_you',
      status: 'needs_you',
      needs: {'kind': kind, 'text': 'why $id', 'category': category},
    );

Json _works(String id) => card(id, column: 'running', status: 'working');

void main() {
  testWidgets('what newly asks, finishes or fails is told once', (
    tester,
  ) async {
    final page = _Page(_Browser())..tasks = [_asks('old'), _works('a')];
    await page.open(tester);
    expect(page.browser.shown, isEmpty, reason: 'the first board is no news');

    page.tasks = [
      _asks('old'),
      _asks('a'),
      _asks('auto', category: 'auto'),
      card('b', column: 'needs_you', status: 'finished'),
    ];
    page.sessions = [
      {'id': 's', 'column': 'needs_you', 'kind': 'finished', 'title': 'Talk'},
    ];
    await page.next(tester);
    expect(
      [for (final n in page.browser.shown) (n.tag, n.title, n.body)],
      [
        ('/#task=a', '❓ Title a', 'why a'),
        ('/#task=b', '✅ Title b', 'doing b'),
        ('/sessions#session=s', '✅ Talk', ''),
      ],
    );

    // A restart of the server may show a board without them for a moment.
    final (tasks, sessions) = (page.tasks, page.sessions);
    page
      ..tasks = []
      ..sessions = [];
    await page.next(tester);
    page
      ..tasks = [...tasks, _asks('c', category: 'auto', kind: 'run_failed')]
      ..sessions = sessions;
    await page.next(tester);
    expect(page.browser.shown.skip(3).single.title, '❌ Title c');
    await page.close(tester);
  });

  testWidgets('many at once are one', (tester) async {
    final page = _Page(_Browser());
    await page.open(tester);
    page.tasks = [
      for (var i = 0; i < 3; i++) _asks('q$i'),
      card('b', column: 'needs_you', status: 'finished'),
    ];
    await page.next(tester);
    expect(page.browser.shown.single.title, '❓ 3   ✅ 1');
    await page.close(tester);
  });

  testWidgets('a page he looks at tells by itself', (tester) async {
    final page = _Page(_Browser()..watched = true);
    await page.open(tester);
    page.tasks = [_asks('a')];
    await page.next(tester);
    page.browser.watched = false;
    await page.next(tester);
    expect(page.browser.shown, isEmpty);
    await page.close(tester);
  });

  testWidgets('a hidden tab still hears, and a click opens the card', (
    tester,
  ) async {
    final page = _Page(_Browser())..tasks = [_works('a')];
    await page.open(tester);
    page.relay.hidden.value = true;
    await page.next(tester); // the timer of the last read in view
    final reads = page.reads;
    page.tasks = [_asks('a')];
    await page.next(tester, kPollAway);
    expect(page.reads, reads + 1);
    page.relay.hidden.value = false;
    page.browser.shown.single.onTap();
    await tester.pump();
    await tester.pump(const Duration(seconds: 1));
    expect(page.bar.current, '/#task=a');
    expect(find.byType(BottomSheet), findsOneWidget);
    await page.close(tester);
  });

  testWidgets('the tab says how many wait, also out of view', (tester) async {
    final page = _Page(_Browser())..tasks = [_asks('a'), _works('b')];
    page.sessions = [
      {'id': 's', 'column': 'needs_you', 'kind': 'finished', 'title': 'Talk'},
    ];
    await page.open(tester);
    expect(page.bar.title, '(2) todoImplementer');

    page.relay.hidden.value = true;
    await page.next(tester); // the timer of the last read in view
    page
      ..tasks = [_works('a'), _works('b')]
      ..sessions = [];
    await page.next(tester, kPollAway);
    expect(page.bar.title, 'todoImplementer');
    page.tasks = [_asks('a'), _works('b')];
    await page.next(tester, kPollAway);
    expect(page.bar.title, '(1) todoImplementer');

    // A new build of the app gives its name again.
    page.relay.hidden.value = false;
    await page.open(tester);
    final title = tester.widget<Title>(find.byType(Title).first);
    expect(title.title, '(1) todoImplementer');
    await page.close(tester);
  });

  testWidgets('without the permission a hidden tab reads nothing', (
    tester,
  ) async {
    final page = _Page(_Browser(AlertPermission.denied));
    await page.open(tester);
    expect(find.byKey(const Key('notes-banner')), findsNothing);
    page.relay.hidden.value = true;
    await page.next(tester);
    final reads = page.reads;
    await page.next(tester, kPollAway * 3);
    expect(page.reads, reads);
    await page.close(tester);
  });

  testWidgets('the banner asks until he answers', (tester) async {
    final browser = _Browser(AlertPermission.unasked)
      ..answer = AlertPermission.unasked;
    final page = _Page(browser);
    await page.open(tester);
    final allow = find.byKey(const Key('notes-allow'));
    await tester.tap(allow);
    await tester.pump();
    expect(allow, findsOneWidget, reason: 'he closed the question');
    browser.answer = AlertPermission.granted;
    await tester.tap(allow);
    await tester.pump();
    expect(allow, findsNothing);
    expect(browser.shown.single.title, kNotesOnTitle);

    page.tasks = [_asks('a')];
    await page.next(tester);
    expect(browser.shown.last.title, '❓ Title a');
    expect(find.byKey(const Key('notes-undrawn')), findsNothing);
    await page.close(tester);
  });

  testWidgets('a browser that cannot draw them is told on the board', (
    tester,
  ) async {
    final page = _Page(_Browser()..draws = false);
    await page.open(tester);
    page.tasks = [_asks('a')];
    await page.next(tester);
    expect(find.text(kNotesUndrawnText), findsOneWidget);
    await page.close(tester);
  });

  testWidgets('two listeners of the board share one read', (tester) async {
    final page = _Page(_Browser())..tasks = [_works('a')];
    final got = <String>[];
    final one = page.relay.boards().listen((b) => got.add('one'));
    await tester.pump();
    final two = page.relay.boards().listen((b) => got.add('two'));
    await tester.pump();
    expect([...got, page.reads], ['one', 'two', 1]);
    unawaited(one.cancel());
    page.tasks = [_works('b')];
    page.relay.refresh();
    await tester.pump();
    expect([...got, page.reads], ['one', 'two', 'two', 2]);
    unawaited(two.cancel());
    page.relay.refresh();
    await tester.pump();
    expect(page.reads, 2);
    final late = page.relay.boards().listen((b) => got.add(b.tasks.single.id));
    await tester.pump();
    expect((got.last, page.reads), ('b', 3));
    unawaited(late.cancel());
  });
}

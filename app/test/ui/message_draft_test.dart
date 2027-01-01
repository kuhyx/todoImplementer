// kuhy, 2026-12-23: "the prompt should stay drafted even when everything
// fails so I can revisit it same with images": the message boxes of a card, a
// session and a new session keep text and images until a send is accepted.
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:design_system/design_system.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/board/board_page.dart';
import 'package:todo_implementer/ui/board/draft_images.dart';
import 'package:todo_implementer/ui/board/image_attach.dart';
import 'package:todo_implementer/ui/board/image_strip.dart';
import 'package:todo_implementer/ui/board/new_task_draft.dart';
import 'package:todo_implementer/ui/sessions/sessions_page.dart';

import '../support/detail_harness.dart';
import '../support/fakes.dart';
import '../support/scratch.dart';
import '../support/session_fakes.dart';

const _badToken = RelayFailed(code: 'forbidden', error: 'bad token');
const _ok = RelayOk({'ok': true, 'refused': false, 'summary': 'ok'});
const _s = 'aaaaaaaa-0000-4000-8000-000000000001';

Finder _key(String k) => find.byKey(Key(k));

Future<FakeRelay> _pump(WidgetTester tester, Widget Function(FakeRelay) page) {
  imagePicker = (from, room) async => [base64Decode(tinyPng)];
  addTearDown(() => imagePicker = pickImages);
  pixel6a(tester);
  final relay = FakeRelay();
  return tester
      .pumpWidget(
        MaterialApp(
          theme: buildDarkTheme(),
          home: Scaffold(body: SafeArea(child: page(relay))),
        ),
      )
      .then((_) => relay);
}

Future<void> _tap(WidgetTester tester, Finder f) async {
  await tester.ensureVisible(f);
  await tester.pump();
  await tester.tap(f);
  await settle(tester);
}

/// Closes the sheet on top, as its back gesture does.
Future<void> _close(WidgetTester tester) async {
  await tester.state<NavigatorState>(find.byType(Navigator).first).maybePop();
  await settle(tester);
}

String _text(WidgetTester tester, String key) =>
    tester.widget<TextField>(_key(key)).controller!.text;

/// Types and attaches one image in the open sheet.
Future<void> _write(WidgetTester tester, String box, String prefix) async {
  await tester.enterText(_key(box), 'a hefty prompt');
  await _tap(tester, _key('$prefix-attach'));
  await _tap(tester, _key('$prefix-gallery'));
  expect(find.byKey(ValueKey('$prefix-image-1')), findsOneWidget);
}

void _kept(WidgetTester tester, String box, String prefix) {
  expect(_text(tester, box), startsWith('a hefty prompt'));
  expect(_text(tester, box), contains('[Image #1]'));
  expect(find.byKey(ValueKey('$prefix-image-1')), findsOneWidget);
}

void _empty(WidgetTester tester, String box, String prefix) {
  expect(_text(tester, box), isEmpty);
  expect(find.byKey(ValueKey('$prefix-image-1')), findsNothing);
}

void main() {
  testWidgets('a card keeps a refused message over its close; an accepted '
      'one clears it', (tester) async {
    final relay = await _pump(tester, (r) => BoardPage(relay: r));
    final c = card('c1', status: 'needs_you', actions: [action('send')]);
    final other = card('c2', status: 'needs_you', actions: [action('send')]);
    relay
      ..outcomes['image_upload'] = _badToken
      ..push(boardJson([c, other]));
    await settle(tester);
    final tile = find.byKey(const ValueKey('card-c1'));
    await _tap(tester, tile);
    await _write(tester, 'send-text', 'sheet');
    await _tap(tester, find.byKey(const ValueKey('action-send')));
    _kept(tester, 'send-text', 'sheet');
    await _close(tester);
    expect(_key('send-text'), findsNothing);
    await _tap(tester, find.byKey(const ValueKey('card-c2')));
    _empty(tester, 'send-text', 'sheet'); // another card's box is its own
    await _close(tester);
    await _tap(tester, tile);
    _kept(tester, 'send-text', 'sheet');
    relay.outcomes.remove('image_upload');
    await _tap(tester, find.byKey(const ValueKey('action-send')));
    await _close(tester);
    await _tap(tester, tile);
    _empty(tester, 'send-text', 'sheet');
  });

  testWidgets('a session keeps a refused prompt over its close', (
    tester,
  ) async {
    final feed = FakeSessionsFeed();
    final relay = await _pump(
      tester,
      (r) => SessionsPage(feed: feed.feed, relay: r, clock: () => sessionsNow),
    );
    relay.outcomes['session_send'] = _badToken;
    feed.push([sessionJson(id: _s, title: 'alpha')]);
    await settle(tester);
    final tile = find.byKey(const ValueKey('session-$_s'));
    await _tap(tester, tile);
    await _write(tester, 'session-text', 'session');
    await _tap(tester, _key('session-send'));
    await _close(tester);
    await _tap(tester, tile);
    _kept(tester, 'session-text', 'session');
    relay.outcomes['session_send'] = _ok;
    await _tap(tester, _key('session-send'));
    await _close(tester);
    await _tap(tester, tile);
    _empty(tester, 'session-text', 'session');
  });

  // kuhy, 2027-01-01: "showed as send but when i opened the task it was gone"
  testWidgets('f5c8036b a message sent mid-turn still shows after a close', (
    tester,
  ) async {
    final feed = FakeSessionsFeed();
    final relay = await _pump(
      tester,
      (r) => SessionsPage(feed: feed.feed, relay: r, clock: () => sessionsNow),
    );
    relay.outcomes['session_send'] = _ok;
    relay.outcomes['session_transcript'] = RelayOk(
      pageJson(_s, [entryJson('reply', text: 'working')], running: true),
    );
    feed.push([sessionJson(id: _s, title: 'alpha')]);
    await settle(tester);
    final tile = find.byKey(const ValueKey('session-$_s'));
    await _tap(tester, tile);
    await tester.enterText(_key('session-text'), 'also this');
    await settle(tester);
    await _tap(tester, _key('session-send'));
    final sent = find.byKey(const ValueKey('transcript-sent-0'));
    expect(sent, findsOneWidget);
    await _close(tester);
    expect(sent, findsNothing);
    await _tap(tester, tile);
    expect(sent, findsOneWidget);
    await _close(tester);
  });

  testWidgets('a new session keeps its prompt over a close', (tester) async {
    final feed = FakeSessionsFeed();
    final relay = await _pump(
      tester,
      (r) => SessionsPage(feed: feed.feed, relay: r, clock: () => sessionsNow),
    );
    relay.outcomes['session_new'] = _badToken;
    feed.push([sessionJson(id: _s, title: 'alpha')]);
    await settle(tester);
    Future<void> open() async {
      await _tap(tester, _key('sessions-new'));
      relay.push(boardJson([card('a1', repo: 'kuhyx/demo')]));
      await settle(tester);
      await _tap(tester, _key('nt-repo-kuhyx/demo'));
    }

    await open();
    await tester.enterText(_key('ns-text'), 'start this');
    await settle(tester);
    await _tap(tester, _key('ns-send'));
    await _close(tester);
    await open();
    expect(_text(tester, 'ns-text'), 'start this');
    relay.outcomes['session_new'] = _ok;
    await _tap(tester, _key('ns-send'));
    await open();
    expect(_text(tester, 'ns-text'), isEmpty);
  });

  test('each box has its own place on the device, apart from the '
      'add-task page', () async {
    SharedPreferences.setMockInitialValues({});
    final root = scratchDir('message-draft');
    addTearDown(() => root.deleteSync(recursive: true));
    PrefsNewTaskDrafts open(String id) => PrefsNewTaskDrafts.message(
      id,
      images: FileDraftImages(root: () async => root, name: 'message-$id'),
    );
    await open('a').saveState(const NewTaskDraft(text: 'one', picked: []));
    await open('a').saveImages([
      Uint8List.fromList([1]),
    ]);
    expect(await open('b').load(), isNull);
    final found = await open('a').load();
    expect(found!.text, 'one');
    expect(found.images, hasLength(1));
    expect((await SharedPreferences.getInstance()).getKeys(), {
      'message.draft.a',
    });
    await open('a').clear();
    expect(await open('a').load(), isNull);
    expect(await PrefsNewTaskDrafts.message('a').load(), isNull);
  });

  test('a box closed while its draft was read takes nothing', () async {
    final text = TextEditingController();
    final images = ImageAttach(text);
    await messageDrafts('x')
        .saveState(const NewTaskDraft(text: 'kept', picked: []));
    final keeper = DraftKeeper.message('x', text, images);
    final started = keeper.start((d) => fail('applied after the close'));
    keeper.dispose();
    await started;
    expect((await messageDrafts('x').load())!.text, 'kept');
  });
}

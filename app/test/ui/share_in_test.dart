// 7b9fab48-1 (kuhy, 2026-12-29): another app shares a screenshot or a text
// straight into the new task form: attached, the cursor in the box, the last
// used repo picked.
import 'dart:async';
import 'dart:convert';

import 'package:design_system/design_system.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/share_in.dart';
import 'package:todo_implementer/ui/board/board_page.dart';
import 'package:todo_implementer/ui/board/new_task_draft.dart';
import 'package:todo_implementer/ui/board/new_task_sheet.dart';
import 'package:todo_implementer/ui/board/repo_chooser.dart';

import '../support/detail_harness.dart';
import '../support/fakes.dart';

const _channel = MethodChannel('todoimpl/share');

Finder _key(String k) => find.byKey(Key(k));

Map<String, Object?> _share({
  String text = '',
  int pictures = 0,
  bool unread = false,
}) => {
  'text': text,
  'files': [
    for (var i = 0; i < pictures; i++)
      {'name': 'Screenshot_$i.png', 'bytes': base64Decode(tinyPng)},
  ],
  'unread': unread,
};

void main() {
  final messenger =
      TestWidgetsFlutterBinding.ensureInitialized().defaultBinaryMessenger;

  /// The shares `Share.kt` holds.
  final native = <Map<String, Object?>>[];

  setUp(() {
    native.clear();
    SharedPreferences.setMockInitialValues({
      'newtask.last_repo': 'kuhyx/other',
    });
    messenger.setMockMethodCallHandler(
      _channel,
      (call) async => native.isEmpty ? null : native.removeAt(0),
    );
  });
  tearDown(() => messenger.setMockMethodCallHandler(_channel, null));

  Future<FakeRelay> board(WidgetTester tester, {bool read = true}) async {
    pixel6a(tester);
    final relay = FakeRelay();
    await tester.pumpWidget(
      MaterialApp(
        theme: buildDarkTheme(),
        home: Scaffold(
          body: SafeArea(
            child: BoardPage(relay: relay, shares: ShareIn()),
          ),
        ),
      ),
    );
    if (read) {
      relay.push(
        boardJson([
          card('a1', repo: 'kuhyx/demo'),
          card('o1', repo: 'kuhyx/other'),
        ]),
      );
    }
    await settle(tester);
    return relay;
  }

  /// A share while the app runs.
  Future<void> share(WidgetTester tester, Map<String, Object?> raw) async {
    native.add(raw);
    await messenger.handlePlatformMessage(
      _channel.name,
      _channel.codec.encodeMethodCall(const MethodCall('shared')),
      (_) {},
    );
    await settle(tester);
  }

  TextField box(WidgetTester tester) => tester.widget(_key('nt-body'));
  String text(WidgetTester tester) => box(tester).controller!.text;
  List<Json> tasks(FakeRelay r) => [
    for (final (k, b) in r.sent)
      if (k == 'new_task') b['args'] as Json,
  ];
  Future<void> send(WidgetTester tester) async {
    await tester.tap(_key('nt-send'));
    await settle(tester);
  }

  testWidgets('a screenshot that starts the app opens the form with it, the '
      'cursor in the box and the last used repo', (tester) async {
    native.add(_share(pictures: 1));
    final relay = await board(tester, read: false);
    expect(find.byType(NewTaskSheet), findsNothing); // no repos yet
    relay.push(boardJson([card('o1', repo: 'kuhyx/other')]));
    await settle(tester);
    expect(_key('nt-image-1'), findsOneWidget);
    expect(_key('nt-repos-folded'), findsOneWidget);
    expect(box(tester).focusNode!.hasFocus, isTrue);
    expect(text(tester), '[Image #1] ');
    expect(box(tester).controller!.selection.baseOffset, 11);
    tester.testTextInput.enterText('[Image #1] The logo is cut');
    await settle(tester);
    await send(tester);
    final task = tasks(relay).single;
    expect(task['repo'], 'kuhyx/other');
    expect(task['title'], 'The logo is cut');
    expect(task['images'], hasLength(1));
    expect(find.byType(NewTaskSheet), findsNothing); // taken once
  });

  testWidgets('several pictures and a text come in one form', (tester) async {
    await board(tester);
    await share(tester, _share(text: 'https://kuhy.dev', pictures: 2));
    expect(text(tester), 'https://kuhy.dev [Image #1] [Image #2] ');
    expect(_key('nt-image-2'), findsOneWidget);
  });

  testWidgets('a share while the form is open goes into it, and keeps the '
      'picked repo', (tester) async {
    await board(tester);
    await tester.tap(_key('new-task'));
    await settle(tester);
    await tester.tap(_key('nt-repo-kuhyx/demo'));
    await tester.enterText(_key('nt-body'), 'Fix it');
    await share(tester, _share(text: 'like this', pictures: 1));
    expect(find.byType(NewTaskSheet, skipOffstage: false), findsOneWidget);
    expect(text(tester), 'Fix it\nlike this [Image #1] ');
    final chooser = tester.widget<RepoChooser>(find.byType(RepoChooser));
    expect(chooser.picked, {'kuhyx/demo'});
  });

  testWidgets('a share into the open form opens the keyboard again', (
    tester,
  ) async {
    await board(tester);
    await share(tester, _share(text: 'First'));
    expect(tester.testTextInput.isVisible, isTrue);
    tester.testTextInput.hide(); // Android does, once he leaves the app
    await share(tester, _share(pictures: 1));
    expect(box(tester).focusNode!.hasFocus, isTrue);
    expect(tester.testTextInput.isVisible, isTrue);
  });

  testWidgets('a draft that waits is kept, the share comes after it', (
    tester,
  ) async {
    await newTaskDrafts.saveState(
      const NewTaskDraft(
        text: 'Half a thought',
        scope: RepoScope.some,
        picked: ['kuhyx/demo'],
      ),
    );
    await board(tester);
    await share(tester, _share(pictures: 1));
    expect(text(tester), 'Half a thought [Image #1] ');
    final chooser = tester.widget<RepoChooser>(find.byType(RepoChooser));
    expect(chooser.picked, {'kuhyx/demo'});
  });

  testWidgets('a share while a task goes out gets a form of its own', (
    tester,
  ) async {
    final relay = await board(tester);
    await share(tester, _share(text: 'First'));
    relay.gate = Completer();
    await send(tester);
    await share(tester, _share(text: 'Second'));
    expect(text(tester), 'First');
    relay
      ..gate!.complete()
      ..gate = null;
    await settle(tester);
    await settle(tester);
    expect(tasks(relay).single['title'], 'First');
    expect(text(tester), 'Second');
  });

  testWidgets('a refused send takes the share that waited', (tester) async {
    final relay = await board(tester);
    await share(tester, _share(text: 'First'));
    relay.gate = Completer();
    await send(tester);
    await share(tester, _share(text: 'Second'));
    relay.outcomes['new_task'] = const RelayFailed(
      code: 'conflict',
      error: 'x',
    );
    relay.gate!.complete();
    await settle(tester);
    expect(text(tester), 'First\nSecond');
    expect(_key('nt-failure'), findsOneWidget);
  });

  testWidgets('a file that cannot be read opens the form and says so', (
    tester,
  ) async {
    await board(tester);
    await share(tester, _share(unread: true));
    expect(find.byType(NewTaskSheet), findsOneWidget);
    expect(find.byIcon(Icons.no_photography_outlined), findsOneWidget);
  });

  testWidgets('the repo a task went to is the one the next share picks; one '
      'that left the board is not', (tester) async {
    SharedPreferences.setMockInitialValues({'newtask.last_repo': 'kuhyx/gone'});
    await board(tester);
    await share(tester, _share(text: 'First'));
    expect(_key('nt-repos'), findsOneWidget); // nothing picked: he picks
    await tester.tap(_key('nt-repo-kuhyx/demo'));
    await tester.tap(_key('nt-repos-done'));
    await settle(tester);
    await send(tester);
    await share(tester, _share(text: 'Second'));
    final chooser = tester.widget<RepoChooser>(find.byType(RepoChooser));
    expect(chooser.picked, {'kuhyx/demo'});
  });

  testWidgets('the new task button opens the form as before, with no repo '
      'picked', (tester) async {
    await board(tester);
    await tester.tap(_key('new-task'));
    await settle(tester);
    expect(_key('nt-repos'), findsOneWidget);
    expect(box(tester).focusNode!.hasFocus, isFalse);
  });
}

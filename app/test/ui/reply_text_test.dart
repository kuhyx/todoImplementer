import 'package:design_system/design_system.dart';
import 'package:design_system/testing.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/sessions_feed.dart';
import 'package:todo_implementer/ui/sessions/transcript_view.dart';

import '../support/fakes.dart';
import '../support/session_fakes.dart';

/// 0513da3c-0: a finished session showed `**Freeze:**` and a commit id in
/// backticks as they were typed, so what kuhy still has to do did not stand
/// out.
const _reply = '''
**Your one step is still the same:** sign in.

- **Freeze:** gone since `7d630750`
- see [the run](https://example.com/run/1)

```sh
make test
```''';

Future<void> _open(WidgetTester tester, List<Json> entries) async {
  pixel6a(tester);
  const id = 'aaaaaaaa-0000-4000-8000-000000000001';
  final relay = FakeRelay()
    ..outcomes['session_transcript'] = RelayOk(pageJson(id, entries));
  final feed = TranscriptFeed(id, relay.send);
  addTearDown(feed.dispose);
  await tester.pumpWidget(
    MaterialApp(
      theme: buildLightTheme(),
      darkTheme: buildDarkTheme(),
      home: Scaffold(body: TranscriptView(feed: feed)),
    ),
  );
  await feed.open();
  await tester.pump();
  await tester.pump(); // a text can be selected one frame after it shows
}

/// The style that [words] are drawn in.
TextStyle _style(WidgetTester tester, String words) {
  TextStyle? found;
  for (final text in tester.widgetList<RichText>(find.byType(RichText))) {
    void visit(InlineSpan span, TextStyle above) {
      if (span is! TextSpan) return;
      final style = above.merge(span.style);
      if (span.text == words) found = style;
      for (final child in span.children ?? const <InlineSpan>[]) {
        visit(child, style);
      }
    }

    visit(text.text, const TextStyle());
  }
  return found ?? fail('"$words" is not on the screen');
}

void main() {
  testWidgets('a reply shows bold text, a list, a commit id and a code block '
      'without their marks', (tester) async {
    await _open(tester, [entryJson('reply', text: _reply)]);
    for (final mark in ['**', '`', '](', '- ']) {
      expect(find.textContaining(mark, findRichText: true), findsNothing);
    }
    expect(
      _style(tester, 'Your one step is still the same:').fontWeight,
      FontWeight.bold,
    );
    expect(_style(tester, 'Freeze:').fontWeight, FontWeight.bold);
    expect(_style(tester, ' sign in.').fontWeight, isNot(FontWeight.bold));
    final id = _style(tester, '7d630750');
    expect(id.fontFamily, 'monospace');
    expect(id.backgroundColor, isNotNull);
    expect(find.text('•'), findsNWidgets(2));
    expect(
      find.descendant(
        of: find.byType(AppWell),
        matching: find.text('make test'),
      ),
      findsOne,
    );
    expect(_style(tester, 'make test').fontFamily, 'monospace');
  });

  testWidgets('his own prompt and the output of a tool stay as they are', (
    tester,
  ) async {
    await _open(tester, [
      entryJson('prompt', text: 'make **this** `bold`'),
      entryJson('tool', name: 'Bash', text: 'ls', id: 't1', output: '**out**'),
    ]);
    expect(find.text('make **this** `bold`'), findsOne);
    await tester.tap(find.byKey(const ValueKey('tool-row-t1')));
    await tester.pump();
    expect(find.text('**out**'), findsOne);
  });

  testWidgets('the whole reply is one selection, copied a block to a line', (
    tester,
  ) async {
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
    await _open(tester, [entryJson('reply', text: _reply)]);
    await tester.longPress(find.text('make test'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Select all'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Copy'));
    await tester.pumpAndSettle();
    expect(copied, '''
Your one step is still the same: sign in.
• Freeze: gone since 7d630750
• see the run
make test''');
  });

  testWidgets('a link opens by a tap and by the keyboard', (tester) async {
    final opened = <Object?>[];
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      const MethodChannel('todoimpl/link'),
      (call) async {
        opened.add(call.arguments);
        return true;
      },
    );
    await _open(tester, [entryJson('reply', text: _reply)]);
    await tester.tap(find.text('the run'));
    expect(opened, ['https://example.com/run/1']);
    Focus.of(tester.element(find.text('the run'))).requestFocus();
    await tester.pump();
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    expect(opened, hasLength(2));
  });

  testWidgets(
    'at twice the text size a link is as big as the words around it',
    (tester) async {
      tester.platformDispatcher.textScaleFactorTestValue = 2;
      addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
      await _open(tester, [
        entryJson('reply', text: 'word'),
        entryJson('reply', text: '[word](https://example.com)'),
      ]);
      final words = find.text('word');
      expect(words, findsNWidgets(2));
      expect(
        tester.getRect(words.first).height,
        moreOrLessEquals(tester.getRect(words.last).height, epsilon: 1),
      );
    },
  );

  testWidgets('it holds WCAG 2.2 AAA', (tester) async {
    await _open(tester, [entryJson('reply', text: _reply)]);
    await expectWcagAaa(tester);
  });
}

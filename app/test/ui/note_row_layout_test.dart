// T2339: the attach menu sits in the text field's row (send on the right) so
// a phone shows it without scrolling, and its sources open on screen; chips
// go above.
import 'dart:convert';
import 'dart:typed_data';

import 'package:design_system/design_system.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/ui/board/board_page.dart';
import 'package:todo_implementer/ui/board/image_strip.dart';

import '../support/detail_harness.dart';
import '../support/fakes.dart';

const _screen = Rect.fromLTWH(0, 0, 540, 1200);
final Uint8List _png = base64Decode(tinyPng);

Finder _key(String k) => find.byKey(Key(k));

void _phone(WidgetTester tester) {
  tester.view
    ..physicalSize = const Size(1080, 2400)
    ..devicePixelRatio = 2
    ..padding = FakeViewPadding.zero
    ..viewInsets = FakeViewPadding.zero;
  addTearDown(tester.view.reset);
}

/// Asserts the row of [prefix]: the attach button left of the field and level
/// with it, its menu's buttons on screen and hit-testable.
Future<void> _expectRow(
  WidgetTester tester,
  String prefix,
  String field,
) async {
  final box = tester.getRect(_key(field));
  final plus = tester.getRect(_key('$prefix-attach'));
  expect(plus.right, lessThanOrEqualTo(box.left));
  expect(plus.center.dy, inInclusiveRange(box.top, box.bottom));
  await tester.tap(_key('$prefix-attach'));
  await settle(tester);
  for (final b in ['gallery', 'camera', 'files']) {
    final f = _key('$prefix-$b');
    expect(f.hitTestable(), findsOneWidget, reason: '$prefix-$b hit-testable');
    final r = tester.getRect(f);
    expect(_screen.contains(r.topLeft), isTrue, reason: '$b top-left');
    expect(_screen.contains(r.bottomRight), isTrue, reason: '$b bottom-right');
  }
}

void main() {
  testWidgets('[T2339] card sheet: buttons share the text field row', (
    tester,
  ) async {
    _phone(tester);
    final relay = FakeRelay();
    await tester.pumpWidget(
      MaterialApp(
        theme: buildDarkTheme(),
        home: Scaffold(
          body: SafeArea(child: BoardPage(relay: relay)),
        ),
      ),
    );
    relay.push(
      boardJson([
        card('a1', repo: 'kuhyx/demo', actions: [action('send')]),
      ]),
    );
    await settle(tester);
    await tester.tap(find.byKey(const ValueKey('card-a1')));
    await settle(tester);
    await _expectRow(tester, 'sheet', 'send-text');
  });
}

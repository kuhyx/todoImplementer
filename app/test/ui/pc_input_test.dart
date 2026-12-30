// The PC page's mouse and keyboard (639bd67e-0): a wheel step or a drag turns
// a sideways pager, Ctrl+Enter sends once.
import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/ui/pc_input.dart';

void main() {
  testWidgets('the wheel and a mouse drag turn the pages', (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        home: MousePager(
          child: FitGrid(
            itemCount: 60,
            columns: 4,
            itemBuilder: (_, i) => Text('$i'),
          ),
        ),
      ),
    );
    final at = tester.getCenter(find.byType(FitGrid));
    final mouse = TestPointer(1, PointerDeviceKind.mouse)..hover(at);
    Future<void> wheel(Offset by) async {
      await tester.sendEventToBinding(mouse.scroll(by));
      await tester.pumpAndSettle();
    }

    expect(find.text('0'), findsOneWidget);
    await wheel(const Offset(0, -50));
    expect(find.text('0'), findsOneWidget, reason: 'no page before the first');
    await wheel(const Offset(0, 50));
    expect(find.text('0'), findsNothing);
    await wheel(const Offset(0, -50));
    expect(find.text('0'), findsOneWidget);
    await tester.dragFrom(
      at,
      const Offset(-500, 0),
      kind: PointerDeviceKind.mouse,
    );
    await tester.pumpAndSettle();
    expect(find.text('0'), findsNothing);
  });

  for (final onCpu in [true, false]) {
    testWidgets('the wheel ${onCpu ? 'jumps' : 'slides'} a page when Flutter '
        'draws on the ${onCpu ? 'CPU' : 'GPU'}', (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: ThemeData(
            dialogTheme: DialogThemeData(
              barrierColor: onCpu ? Colors.transparent : null,
            ),
          ),
          home: MousePager(
            child: PageView(children: const [Text('0'), Text('1'), Text('2')]),
          ),
        ),
      );
      final mouse = TestPointer(1, PointerDeviceKind.mouse)
        ..hover(tester.getCenter(find.byType(PageView)));
      Future<void> wheel() =>
          tester.sendEventToBinding(mouse.scroll(const Offset(0, 50)));
      await wheel();
      await wheel(); // one page per turn, however fast the wheel
      await tester.pump();
      expect(find.text('0'), onCpu ? findsNothing : findsOneWidget);
      await tester.pump(const Duration(milliseconds: 250));
      await tester.pumpAndSettle();
      expect(find.text('1'), findsOneWidget);
      await wheel();
      await tester.pump(const Duration(milliseconds: 250));
      await tester.pumpAndSettle();
      expect(find.text('2'), findsOneWidget);
    });
  }

  testWidgets('Ctrl+Enter sends once until it ended', (tester) async {
    var sent = 0;
    final done = Completer<void>();
    Widget page({required bool on}) => MaterialApp(
      home: Material(
        child: CtrlEnter(
          onSend: on
              ? () {
                  sent++;
                  return done.future;
                }
              : null,
          child: const TextField(autofocus: true, maxLines: 3),
        ),
      ),
    );
    Future<void> press() async {
      await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
      await tester.pump();
    }

    await tester.pumpWidget(page(on: false));
    await tester.pump();
    await press();
    expect(sent, 0);
    await tester.pumpWidget(page(on: true));
    await press();
    await press();
    expect(sent, 1);
    done.complete();
    await tester.pump();
    await press();
    expect(sent, 2);
  });
}

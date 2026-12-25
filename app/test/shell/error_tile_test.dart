import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/shell/error_tile.dart';

class _Throws extends StatelessWidget {
  const new();

  @override
  Widget build(BuildContext context) => throw StateError('board broke');
}

void main() {
  testWidgets('[460be3e7] a build error draws the error tile, not grey', (
    tester,
  ) async {
    final before = ErrorWidget.builder;
    addTearDown(() => ErrorWidget.builder = before);
    installErrorTile();
    final copied = <String>[];
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      SystemChannels.platform,
      (call) async {
        if (call.method == 'Clipboard.setData') {
          copied.add((call.arguments as Map)['text'] as String);
        }
        return null;
      },
    );
    await tester.pumpWidget(const MaterialApp(home: Scaffold(body: _Throws())));
    expect(tester.takeException(), isA<StateError>());
    expect(find.byType(ErrorTile), findsOneWidget);
    final icon = tester.widget<Icon>(
      find.descendant(of: find.byType(ErrorTile), matching: find.byType(Icon)),
    );
    expect(icon.semanticLabel, contains('board broke'));
    expect(find.byType(Text), findsNothing);
    await tester.longPress(find.byKey(const Key('build-error')));
    expect(copied.single, contains('Bad state: board broke'));
    // The whole tile takes the long press, not only its glyph.
    await tester.longPressAt(
      tester.getTopLeft(find.byKey(const Key('build-error'))) +
          const Offset(4, 4),
    );
    expect(copied, hasLength(2));
  });

  test('errorText names the widget when Flutter knows it', () {
    final details = FlutterErrorDetails(
      exception: StateError('x'),
      context: ErrorDescription('building Board'),
    );
    expect(errorText(details), 'Bad state: x (building Board)');
    expect(
      errorText(FlutterErrorDetails(exception: StateError('y'))),
      'Bad state: y',
    );
  });
}

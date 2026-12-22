import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/ui/board/free_chips.dart';

Finder _key(String k) => find.byKey(Key(k));

Future<void> _show(WidgetTester tester, Json? usage, {double width = 700}) =>
    tester.pumpWidget(
      MaterialApp(
        home: Center(
          child: Material(
            child: SizedBox(
              width: width,
              child: FreeChips(usage: usage),
            ),
          ),
        ),
      ),
    );

void main() {
  const free = {
    'state': 'ok',
    'quotas': [
      {'total': 100, 'used': 40},
      {'total': 10, 'used': 30},
    ],
    'tokens': {'ours': null, 'in': 1000, 'out': 500},
  };

  test('left never counts an overdrawn quota; ours wins over all', () {
    expect(freeLeft(free), 60);
    expect(freeUsed(free), 1500);
    expect(
      freeUsed(const {
        'tokens': {'ours': 7, 'in': 1, 'out': 1},
      }),
      7,
    );
    expect(freeLeft(const {}), isNull);
    expect(freeUsed(const {}), isNull);
  });

  testWidgets('chips show when wide, not on a phone', (tester) async {
    const usage = {
      'free': free,
      'nolimit': {'active': false, 'repo': 'tutor', 'result': 'red'},
    };
    await _show(tester, usage);
    expect(find.text('60'), findsOneWidget);
    expect(find.text('1.5k'), findsOneWidget);
    expect(find.text('tutor'), findsOneWidget);
    expect(_key('nolimit-result'), findsOneWidget);
    await _show(tester, usage, width: 100);
    expect(_key('free-left'), findsNothing);
  });

  testWidgets('a runner that never ran shows nothing', (tester) async {
    await _show(tester, const {
      'nolimit': {'active': false, 'repo': null, 'result': null},
    });
    expect(_key('nolimit'), findsNothing);
    await _show(tester, const {
      'nolimit': {'active': true, 'repo': null, 'result': null},
    });
    expect(_key('nolimit'), findsOneWidget);
    await _show(tester, null);
    expect(_key('nolimit'), findsNothing);
  });
}

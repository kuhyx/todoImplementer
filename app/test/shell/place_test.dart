import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:todo_implementer/shell/place.dart';

const _channel = MethodChannel('todoimpl/place');

Widget _list(String key, {int rows = 100}) => ListView(
  key: ValueKey(key),
  children: [
    for (var i = 0; i < rows; i++) SizedBox(height: 50, child: Text('$key $i')),
  ],
);

Widget _app(Widget home) => MaterialApp(
  navigatorObservers: [place],
  builder: (_, child) => KeepPlace(child: child!),
  home: Scaffold(body: home),
);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  var updated = false;
  late List<bool> told;

  Future<void> start() async {
    place = Place();
    await place.open(await SharedPreferences.getInstance());
  }

  setUp(() async {
    SharedPreferences.setMockInitialValues({});
    updated = false;
    told = [];
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(_channel, (call) async {
          if (call.method == 'back') return updated;
          told.add(call.arguments as bool);
          return null;
        });
    await start();
  });
  tearDown(() => place = Place());

  Future<void> sheet(WidgetTester t, String? name, Widget body) async {
    showModalBottomSheet<void>(
      context: t.element(find.byType(Scaffold).first),
      routeSettings: RouteSettings(name: name),
      isScrollControlled: true,
      builder: (_) => SizedBox(height: 500, child: body),
    ).ignore();
    await t.pumpAndSettle();
  }

  double at(WidgetTester t, String key) => t
      .state<ScrollableState>(
        find.descendant(
          of: find.byKey(ValueKey(key)),
          matching: find.byType(Scrollable),
        ),
      )
      .position
      .pixels;

  testWidgets('an update brings the sheet and both scrolls back', (t) async {
    await t.pumpWidget(_app(_list('board')));
    await t.drag(find.byKey(const ValueKey('board')), const Offset(0, -700));
    await t.pumpAndSettle();
    await sheet(t, '/#task=ab-0', _list('note'));
    await t.drag(find.byKey(const ValueKey('note')), const Offset(0, -300));
    await t.pumpAndSettle();
    final was = (at(t, 'board'), at(t, 'note'));
    expect(was.$1, greaterThan(600));
    expect(was.$2, greaterThan(200));
    expect(place.keeps, isTrue);
    expect(told.last, isTrue);

    updated = true;
    await t.pumpWidget(const SizedBox());
    await start();
    expect(place.back('session'), isNull);
    expect(place.back('task'), 'ab-0');
    expect(place.back('task'), isNull);
    // The page is short at first, as while it loads.
    await t.pumpWidget(_app(_list('board', rows: 13)));
    await t.pump();
    await t.pumpWidget(_app(_list('board')));
    await t.pumpAndSettle();
    await sheet(t, '/#task=ab-0', _list('note'));
    expect((at(t, 'board'), at(t, 'note')), was);
    await t.pump(const Duration(seconds: 20));
  });

  testWidgets('an update brings back the page he turned to', (t) async {
    Widget pages(double height) => _app(
      SizedBox(
        height: height,
        child: PageView(
          key: const ValueKey('grid'),
          children: [for (var i = 0; i < 4; i++) Text('page $i')],
        ),
      ),
    );
    Future<void> again(double height) async {
      await t.pumpWidget(pages(height));
      await t.pumpAndSettle();
      await t.fling(find.byType(PageView), const Offset(-300, 0), 2000);
      await t.pumpAndSettle();
      expect(find.text('page 1'), findsOneWidget);
      updated = true;
      await t.pumpWidget(const SizedBox());
      await start();
      await t.pumpWidget(pages(height));
      await t.pumpAndSettle();
    }

    await again(40); // a row of chips is no page
    expect(find.text('page 0'), findsOneWidget);
    await again(400);
    expect(find.text('page 1'), findsOneWidget);
    await t.pump(const Duration(seconds: 20));
  });

  testWidgets('a start without an update begins anew', (t) async {
    await t.pumpWidget(_app(_list('board')));
    await t.drag(find.byKey(const ValueKey('board')), const Offset(0, -700));
    await t.pumpAndSettle();
    await sheet(t, '/#task=ab-0', const SizedBox());
    await t.pumpWidget(const SizedBox());
    await start();
    expect(place.back('task'), isNull);
    await t.pumpWidget(_app(_list('board')));
    await t.pumpAndSettle();
    expect(at(t, 'board'), 0);
  });

  testWidgets('a finger on the screen ends the way back', (t) async {
    await t.pumpWidget(_app(_list('board')));
    await t.drag(find.byKey(const ValueKey('board')), const Offset(0, -700));
    await t.pumpAndSettle();
    updated = true;
    await t.pumpWidget(const SizedBox());
    await start();
    await t.pumpWidget(_app(const SizedBox.expand()));
    await t.tapAt(const Offset(100, 100));
    await t.pumpWidget(_app(_list('board')));
    await t.pumpAndSettle();
    expect(at(t, 'board'), 0);
  });

  testWidgets('what a restart would lose holds the update back', (t) async {
    await t.pumpWidget(_app(const SizedBox.expand()));
    expect(place.keeps, isTrue);
    place.holds('board', true);
    expect(place.keeps, isFalse);
    place.tab = 'sessions';
    expect(place.keeps, isTrue);
    place
      ..tab = 'board'
      ..holds('board', false);
    expect(place.keeps, isTrue);

    await sheet(t, null, const SizedBox()); // a form, a filter
    expect(place.keeps, isFalse);
    Navigator.of(t.element(find.byType(Scaffold).first)).pop();
    await t.pumpAndSettle();
    expect(place.keeps, isTrue);

    await sheet(t, '/#task=ab-0', _list('note'));
    expect(place.keeps, isTrue);
    await t.tap(find.text('note 1')); // it may have opened or picked something
    expect(place.keeps, isFalse);
    Navigator.of(t.element(find.byType(Scaffold).first)).pop();
    await t.pumpAndSettle();
    expect(place.keeps, isTrue);

    place.tab = 'usage';
    expect(place.keeps, isTrue);
    await t.tapAt(const Offset(100, 100));
    expect(place.keeps, isFalse);
    place.tab = 'board';
    expect(place.keeps, isTrue);
    await t.pumpAndSettle();
    expect(told.last, isTrue);
  });

  testWidgets('an open keyboard holds the update back', (t) async {
    await t.pumpWidget(_app(const SizedBox.expand()));
    t.view.viewInsets = const FakeViewPadding(bottom: 300);
    addTearDown(t.view.reset);
    await t.pump();
    expect(place.keeps, isFalse);
    t.view.resetViewInsets();
    await t.pump();
    expect(place.keeps, isTrue);
  });
}

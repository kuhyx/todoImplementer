// The file a session made (7fedabfb-2): Open and Open folder on its card,
// its sheet and his own session's card, on the PC page only.
import 'package:design_system/design_system.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/board/board_page.dart';

import '../support/card_sheet_open.dart';
import '../support/fakes.dart';

const _path = '/home/kuhy/Downloads/navy-ships-3d.html';
const _sid = 'aaaaaaaa-0000-4000-8000-000000000001';

class _PcFake extends FakeRelay implements PcRelay {}

Json _card({bool enabled = true}) => needsCard([
  action('send'),
  action('open-file', value: _path, enabled: enabled),
  action('open-folder', value: _path, enabled: enabled),
]);

Json _session({String? file}) => {
  'id': _sid,
  'column': 'needs_you',
  'kind': 'finished',
  'title': 'alpha',
  'updated': 1,
  'file': file,
};

Future<void> _show(WidgetTester tester, FakeRelay relay, Json board) async {
  pixel6a(tester); // the narrowest tiles
  await tester.pumpWidget(
    MaterialApp(
      theme: buildDarkTheme(),
      home: Scaffold(body: BoardPage(relay: relay)),
    ),
  );
  relay.push(board);
  await tester.pumpAndSettle();
}

final Finder _file = find.byKey(const ValueKey('tile-open-file'));
final Finder _folder = find.byKey(const ValueKey('tile-open-folder'));

void main() {
  testWidgets('a tile opens the file and its folder, not the sheet', (
    tester,
  ) async {
    final relay = _PcFake();
    await _show(tester, relay, boardJson([_card()]));
    expect(find.byTooltip('open navy-ships-3d.html'), findsOneWidget);
    await tester.tap(_file);
    await tester.pumpAndSettle();
    await tester.tap(_folder);
    await tester.pumpAndSettle();
    expect(relay.sent.map((s) => s.$1), ['task_open_file', 'task_open_folder']);
    expect(relay.sent.first.$2, {'card': 'c1', 'args': <String, dynamic>{}});
  });

  testWidgets('the phone has no screen of the PC: no button', (tester) async {
    await _show(
      tester,
      FakeRelay(),
      boardJson(
        [_card()],
        extra: {
          'sessions': [_session(file: _path)],
        },
      ),
    );
    expect(_file, findsNothing);
    expect(_folder, findsNothing);
  });

  testWidgets('the sheet stays open after Open, and says a refusal', (
    tester,
  ) async {
    final relay = _PcFake();
    relay.outcomes['task_open_file'] = const RelayFailed(
      code: 'conflict',
      error: 'the file is gone',
    );
    await _show(tester, relay, boardJson([_card()]));
    await tester.tap(find.byKey(const ValueKey('card-c1')));
    await tester.pumpAndSettle();
    expect(find.text('Open navy-ships-3d.html'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('action-open-folder')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('file-failure')), findsNothing);
    await tester.tap(find.byKey(const ValueKey('action-open-file')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('file-failure')), findsOneWidget);
    expect(find.text('Open navy-ships-3d.html'), findsOneWidget);
  });

  testWidgets('with no display both are grey and say why', (tester) async {
    final relay = _PcFake();
    await _show(tester, relay, boardJson([_card(enabled: false)]));
    expect(find.byTooltip('navy-ships-3d.html: why open-file'), findsOneWidget);
    await tester.tap(_file); // goes to the tile: its sheet
    await tester.pumpAndSettle();
    expect(relay.acts, isEmpty);
  });

  testWidgets("his own session's card opens its file; ok false is a refusal", (
    tester,
  ) async {
    final relay = _PcFake();
    relay.scripts['session_open'] = const [
      RelayOk({}),
      RelayOk({'ok': false, 'refused': true, 'summary': 'the file is gone'}),
    ].toList();
    await _show(
      tester,
      relay,
      boardJson(
        [],
        extra: {
          'sessions': [_session(file: _path)],
        },
      ),
    );
    // it says it is done, and its row is so full that Done's area is under
    // the file's buttons: they win
    final area = find.byKey(const ValueKey('session-done-$_sid'));
    expect(tester.getRect(area).contains(tester.getCenter(_file)), isTrue);
    await tester.tap(_file);
    await tester.pumpAndSettle();
    expect(relay.sent.single.$2, {
      'args': {'id': _sid, 'what': 'file'},
    });
    expect(find.byKey(const Key('file-failure')), findsNothing);
    await tester.tap(_folder);
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('file-failure')), findsOneWidget);
    expect(find.byTooltip('the file is gone'), findsOneWidget);
    relay.push(
      boardJson(
        [],
        extra: {
          'sessions': [_session()],
        },
      ),
    );
    await tester.pumpAndSettle();
    expect(_file, findsNothing);
  });
}

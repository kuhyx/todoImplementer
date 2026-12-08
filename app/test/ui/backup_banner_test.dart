// ac034412-0: while the /sdcard backup lacks "All files access", the board
// shows a one-tap banner; it never blocks the board and goes once granted.
import 'package:design_system/design_system.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:todo_implementer/sync/local_copy.dart';
import 'package:todo_implementer/sync/uninstall_backup.dart';
import 'package:todo_implementer/ui/board/backup_banner.dart';
import 'package:todo_implementer/ui/board/board_page.dart';

import '../support/backup_fakes.dart';
import '../support/fakes.dart';

void main() {
  Future<(FakeAccess, FakeRelay)> open(WidgetTester tester) async {
    SharedPreferences.setMockInitialValues({});
    final access = FakeAccess(grants: false);
    final backup = SdcardBackup(files: MemoryBackupFiles(), access: access);
    await tester.runAsync(
      () async => backup.attach(
        PrefsLocalCopy(await SharedPreferences.getInstance()),
        null,
      ),
    );
    pixel6a(tester);
    final relay = FakeRelay();
    await tester.pumpWidget(
      MaterialApp(
        theme: buildDarkTheme(),
        home: Scaffold(
          body: SafeArea(
            child: BoardPage(relay: relay, backup: backup),
          ),
        ),
      ),
    );
    relay.push(boardJson([card('c1', title: 'still works')]));
    await tester.pump();
    return (access, relay);
  }

  testWidgets('[ac034412-0] the banner shows and the board still works', (
    tester,
  ) async {
    final (access, _) = await open(tester);
    expect(find.text(kBackupBannerText), findsOneWidget);
    await tester.tap(find.text('still works'));
    await tester.pumpAndSettle();
    expect(find.byType(BottomSheet), findsOneWidget);
    expect(access.asked, 0);
  });

  testWidgets('[ac034412-0] a tap asks; a grant hides the banner', (
    tester,
  ) async {
    final (access, _) = await open(tester);
    await tester.tap(find.byKey(const Key('backup-banner')));
    await tester.pump();
    expect(access.asked, 1);
    expect(find.text(kBackupBannerText), findsOneWidget);
    // Granted on the system page, then back to the app.
    access.held = true;
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pump();
    await tester.pump();
    expect(find.text(kBackupBannerText), findsNothing);
  });

  testWidgets('[ac034412-0] no banner off Android', (tester) async {
    pixel6a(tester);
    final relay = FakeRelay();
    await tester.pumpWidget(
      MaterialApp(
        theme: buildDarkTheme(),
        home: Scaffold(body: BoardPage(relay: relay)),
      ),
    );
    relay.push(boardJson([card('c1')]));
    await tester.pump();
    expect(find.byKey(const Key('backup-banner')), findsNothing);
  });
}

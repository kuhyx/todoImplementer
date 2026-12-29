import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/config/firebase_config.dart';
import 'package:todo_implementer/shell/app.dart';
import 'package:todo_implementer/shell/error_tile.dart';
import 'package:todo_implementer/site/site_app.dart';
import 'package:todo_implementer/site/site_relay.dart';
import 'package:todo_implementer/site/site_shell.dart';
import 'package:todo_implementer/sync/click_names.dart';
import 'package:todo_implementer/sync/home_widget.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/page_address.dart';
import 'package:todo_implementer/sync/page_env.dart';
import 'package:todo_implementer/sync/services.dart';
import 'package:todo_implementer/ui/board/first_picture.dart';

// The entry point is the one line flutter_test cannot run; everything it
// builds (TodoImplementerApp, AppServices.open) is tested.
// coverage:ignore-start
void main() {
  final bar = siteApp ? null : openAddressBar(); // before the engine starts
  WidgetsFlutterBinding.ensureInitialized();
  installErrorTile();
  if (siteApp) {
    runApp(SiteShell(relay: SiteRelay.open()));
    return;
  }
  final page = pageEnv;
  if (page != null && (page.still || page.path == '/')) {
    firstPicture.hold(still: page.still);
    holdPage(firstPicture.drawn);
  }
  if (page != null) tellClicks(Uri.base);
  final start = LoadSteps(last: const []);
  runApp(
    TodoImplementerApp(
      start: start,
      address: bar == null ? null : PageAddress(bar),
      nightLock: page == null,
      services: page == null
          ? start.run(() => AppServices.open(FirebaseConfig.compiled))
          : Future.value(AppServices.page(page)),
    ),
  );
}

/// The home screen widget's own start (`Widget.kt`): no page, one read of the
/// board for each ask.
@pragma('vm:entry-point')
void widgetMain() => serveWidget(FirebaseConfig.compiled);
// coverage:ignore-end

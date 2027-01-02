import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:material_ui/material_ui.dart'
    as mui
    show DefaultMaterialLocalizations;
import 'package:todo_implementer/shell/night_lock.dart';
import 'package:todo_implementer/shell/place.dart';
import 'package:todo_implementer/shell/shell.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/page_address.dart';
import 'package:todo_implementer/sync/services.dart';
import 'package:todo_implementer/ui/gate.dart';
import 'package:todo_implementer/ui/load_progress.dart';

/// Root widget: the shared dark theme around the sign-in/unlock gate and
/// the three-page shell. Without [services] (tests of the bare shell) it
/// shows the shell with placeholder pages.
class TodoImplementerApp extends StatelessWidget {
  /// Creates the app.
  const new({
    this.services,
    this.start,
    this.address,
    this.nightLock = true,
    super.key,
  });

  /// The production (or fake) services, built once at start.
  final Future<AppServices>? services;

  /// The steps [services] goes through.
  final LoadSteps? start;

  /// The browser's address, on the PC page only.
  final PageAddress? address;

  /// Whether the night hides the app: on the phone, never on the PC page
  /// (the server itself refuses a public page at night).
  final bool nightLock;

  @override
  Widget build(BuildContext context) {
    final services = this.services;
    return MaterialApp(
      debugShowCheckedModeBanner: false,
      // The browser tab's name. Asked for again on each build of the app, so a
      // later one keeps the count.
      onGenerateTitle: (_) => address?.title ?? kPageTitle,
      theme: buildLightTheme(),
      darkTheme: buildDarkTheme(),
      navigatorObservers: [?address, place],
      builder: (context, child) {
        final app = KeepPlace(
          child: ClearFocus(child: child ?? const SizedBox()),
        );
        return nightLock ? NightLock(child: app) : app;
      },
      // crdt_sync_flutter's dialogs (passphrase) are material_ui widgets: they
      // look up material_ui's MaterialLocalizations, which flutter/material's
      // MaterialApp does not provide. Without this the lock button throws.
      localizationsDelegates: const [
        mui.DefaultMaterialLocalizations.delegate,
        DefaultMaterialLocalizations.delegate,
        DefaultWidgetsLocalizations.delegate,
      ],
      home: services == null
          ? const Shell()
          : FutureBuilder<AppServices>(
              future: services,
              builder: (context, snap) => switch (snap.data) {
                final s? => AppGate(services: s, address: address),
                null => Scaffold(
                  body: Center(
                    child: LoadProgress(
                      start ?? LoadSteps(),
                      spoken: 'the app',
                    ),
                  ),
                ),
              },
            ),
    );
  }
}

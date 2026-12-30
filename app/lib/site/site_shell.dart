/// The demo's root: the board alone, over this browser's cards. No sign-in,
/// night lock, sessions or usage pages.
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:material_ui/material_ui.dart'
    as mui
    show DefaultMaterialLocalizations;
import 'package:todo_implementer/site/site_relay.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/ui/board/board_page.dart';
import 'package:todo_implementer/ui/load_progress.dart';

/// Root widget of the demo.
class SiteShell extends StatelessWidget {
  /// Creates the root over [relay].
  new({required this.relay, super.key});

  /// The browser's board.
  final Future<SiteRelay> relay;

  final _load = LoadSteps(last: const [LoadStep.kept], requests: 0);

  @override
  Widget build(BuildContext context) => MaterialApp(
    debugShowCheckedModeBanner: false,
    title: 'todoImplementer',
    theme: buildLightTheme(),
    darkTheme: buildDarkTheme(),
    localizationsDelegates: const [
      mui.DefaultMaterialLocalizations.delegate,
      DefaultMaterialLocalizations.delegate,
      DefaultWidgetsLocalizations.delegate,
    ],
    home: FutureBuilder<SiteRelay>(
      future: relay,
      builder: (context, snap) => Scaffold(
        body: SafeArea(
          child: switch (snap.data) {
            final r? => BoardPage(
              relay: r,
              header: Align(
                alignment: Alignment.centerRight,
                child: IconButton(
                  key: const Key('reset-sample'),
                  tooltip: 'sample',
                  icon: const Icon(Icons.restart_alt, semanticLabel: 'sample'),
                  onPressed: () => unawaited(r.reset()),
                ),
              ),
            ),
            null => Center(child: LoadProgress(_load, spoken: 'the demo')),
          },
        ),
      ),
    ),
  );
}

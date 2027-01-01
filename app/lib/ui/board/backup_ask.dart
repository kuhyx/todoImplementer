/// The one-tap board row shown while the uninstall backup lacks its
/// storage permission (ac034412-0): a tap opens the system "All files
/// access" page; it is checked again whenever the app comes back to the
/// front, and gone once granted. It never blocks the board.
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/sync/uninstall_backup.dart';

/// The row's text.
const kBackupAskText = 'Backup?';

/// The row for [backup].
class BackupAsk extends StatefulWidget {
  /// Creates the row.
  const new({required this.backup, super.key});

  /// The mirror whose permission it asks for.
  final SdcardBackup backup;

  @override
  State<BackupAsk> createState() => _BackupAskState();
}

class _BackupAskState extends State<BackupAsk> with WidgetsBindingObserver {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      unawaited(widget.backup.recheck());
    }
  }

  @override
  Widget build(BuildContext context) => ValueListenableBuilder<bool>(
    valueListenable: widget.backup.missing,
    builder: (context, missing, _) => !missing
        ? const SizedBox.shrink()
        : AppCard(
            key: const Key('backup-banner'),
            padding: EdgeInsets.zero,
            child: ListTile(
              leading: Icon(
                Icons.sd_card_alert,
                color: context.statusColors.danger,
              ),
              title: const Text(kBackupAskText),
              trailing: IconButton(
                key: const Key('backup-allow'),
                tooltip: 'allow',
                icon: const Icon(Icons.chevron_right),
                onPressed: () => unawaited(widget.backup.ask()),
              ),
            ),
          ),
  );
}

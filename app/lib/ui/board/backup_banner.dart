/// The one-tap board banner shown while the uninstall backup lacks its
/// storage permission (ac034412-0): a tap opens the system "All files
/// access" page; it is checked again whenever the app comes back to the
/// front, and gone once granted. It never blocks the board.
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/sync/uninstall_backup.dart';

/// The banner's text.
const kBackupBannerText =
    "Drafts and unsent tasks aren't backed up: allow storage";

/// The banner for [backup].
class BackupBanner extends StatefulWidget {
  /// Creates the banner.
  const new({required this.backup, super.key});

  /// The mirror whose permission it asks for.
  final SdcardBackup backup;

  @override
  State<BackupBanner> createState() => _BackupBannerState();
}

class _BackupBannerState extends State<BackupBanner>
    with WidgetsBindingObserver {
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
        : Material(
            key: const Key('backup-banner'),
            color: AppPalette.danger.withValues(alpha: 0.15),
            child: InkWell(
              onTap: () => unawaited(widget.backup.ask()),
              child: const Padding(
                padding: EdgeInsets.all(AppSpacing.sm),
                child: Row(
                  children: [
                    Icon(Icons.sd_card_alert, color: AppPalette.danger),
                    SizedBox(width: AppSpacing.sm),
                    Expanded(child: Text(kBackupBannerText)),
                  ],
                ),
              ),
            ),
          ),
  );
}

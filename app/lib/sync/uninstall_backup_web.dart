/// The web build keeps no backup: it has no files and no uninstall.
library;

import 'package:todo_implementer/sync/uninstall_backup_base.dart';

export 'package:todo_implementer/sync/uninstall_backup_base.dart';

/// The mirror this platform uses: off.
SdcardBackup platformSdcardBackup() => SdcardBackup.off();

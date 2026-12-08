/// The outbox and add-task draft backup on shared storage (Android only;
/// ac034412-0). See `uninstall_backup_base.dart`.
library;

import 'package:todo_implementer/sync/uninstall_backup_io.dart'
    if (dart.library.js_interop) 'package:todo_implementer/sync/uninstall_backup_web.dart';

export 'package:todo_implementer/sync/uninstall_backup_io.dart'
    if (dart.library.js_interop) 'package:todo_implementer/sync/uninstall_backup_web.dart';

/// The mirror the app uses (tests swap in their own).
SdcardBackup sdcardBackup = platformSdcardBackup();

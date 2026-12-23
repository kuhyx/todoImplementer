import 'package:todo_implementer/sync/page_address.dart';
import 'package:todo_implementer/sync/page_env_base.dart';

export 'package:todo_implementer/sync/page_env_base.dart';

/// No page on the phone.
PageEnv? get pageEnv => null;

/// No address bar on the phone.
AddressBar? openAddressBar() => null;

/// Nothing to reload on the phone.
void reloadPage() {}

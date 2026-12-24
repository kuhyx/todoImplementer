import 'package:todo_implementer/sync/page_address.dart';
import 'package:todo_implementer/sync/page_env_base.dart';

export 'package:todo_implementer/sync/page_env_base.dart';

/// No page on the phone.
PageEnv? get pageEnv => null;

/// No address bar on the phone.
AddressBar? openAddressBar() => null;

/// Nothing is read ahead on the phone.
Future<String?>? takeEarly(String target) => null;

/// Nothing to reload on the phone.
void reloadPage() {}

/// The phone has no picture of the page to take away.
void holdPage(Future<void> drawn) {}

/// Nothing to get ahead on the phone.
Future<void> renewPage() async {}

/// The phone runs what is installed.
bool pageRenewed() => false;

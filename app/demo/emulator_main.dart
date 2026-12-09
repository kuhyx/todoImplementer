// Emulator entry point: the real app (relay, sessions, outbox) signed in
// with the PC's stored Firebase session instead of Google sign-in, which a
// Play-less emulator image cannot do. Build with `--target
// demo/emulator_main.dart --dart-define=EMU_REFRESH_TOKEN=<token>` and a
// `SYNC_NAMESPACE=sandbox/<slot>` so it never touches the live board.
// Outside lib/: it ships in no release build.
import 'package:crdt_sync/crdt_sync.dart'
    show FirebaseCredentials, InMemoryCredentialStore;
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/config/firebase_config.dart';
import 'package:todo_implementer/shell/app.dart';
import 'package:todo_implementer/shell/error_tile.dart';
import 'package:todo_implementer/sync/services.dart';

const _refresh = String.fromEnvironment('EMU_REFRESH_TOKEN');

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  installErrorTile();
  // An expired id token: the provider refreshes it on first use.
  final seeded = FirebaseCredentials(
    idToken: '',
    refreshToken: _refresh,
    expiresAt: DateTime.fromMillisecondsSinceEpoch(0),
  );
  runApp(
    TodoImplementerApp(
      services: AppServices.open(
        FirebaseConfig.compiled,
        store: InMemoryCredentialStore(seeded),
      ),
    ),
  );
}

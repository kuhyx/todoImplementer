/// Everything the app talks to, built once per start.
library;

import 'dart:async' show unawaited;

import 'package:crdt_sync/crdt_sync.dart' show FirebaseCredentialStore;
import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart' show AppLifecycleListener;
import 'package:http/http.dart' as http;
import 'package:rtdb_relay/rtdb_relay.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:todo_implementer/config/firebase_config.dart';
import 'package:todo_implementer/notify/desk_alerts.dart';
import 'package:todo_implementer/notify/desk_notes.dart';
import 'package:todo_implementer/notify/phone_push.dart';
import 'package:todo_implementer/shell/last_tab.dart';
import 'package:todo_implementer/shell/place.dart';
import 'package:todo_implementer/sync/archive_feed.dart';
import 'package:todo_implementer/sync/archive_store.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/early_client.dart';
import 'package:todo_implementer/sync/given_tasks.dart';
import 'package:todo_implementer/sync/google_sign_in_backend.dart';
import 'package:todo_implementer/sync/home_widget.dart';
import 'package:todo_implementer/sync/http_relay.dart';
import 'package:todo_implementer/sync/layout.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/local_copy.dart';
import 'package:todo_implementer/sync/login_mirror_startup.dart';
import 'package:todo_implementer/sync/offline_relay.dart';
import 'package:todo_implementer/sync/page_env.dart';
import 'package:todo_implementer/sync/rtdb_board_relay.dart';
import 'package:todo_implementer/sync/sessions_feed.dart';
import 'package:todo_implementer/sync/share_in.dart';
import 'package:todo_implementer/sync/snap_reader.dart';
import 'package:todo_implementer/sync/step_client.dart';
import 'package:todo_implementer/sync/step_times.dart';
import 'package:todo_implementer/sync/uninstall_backup.dart';
import 'package:todo_implementer/sync/usage_relay.dart';
import 'package:todo_implementer/ui/board/new_task_draft.dart';
import 'package:uuid/uuid.dart';

const _devKey = 'todoimpl.device_id';

/// This install's device id: a uuid made on first start, never a fixed
/// `phone` or `pc` (two installs must never share one).
Future<String> deviceId() async {
  final prefs = await SharedPreferences.getInstance();
  final known = prefs.getString(_devKey);
  if (known != null) return known;
  final made = const Uuid().v4();
  await prefs.setString(_devKey, made);
  return made;
}

/// The session, the sealed client, the key gate and the board relay.
class AppServices {
  /// Creates the bundle (tests pass fakes).
  const new({
    required this.config,
    required this.auth,
    required this.gate,
    required this.relay,
    this.sessions,
    this.usage,
    this.archive,
    this.page,
    this.push,
    this.notes,
    this.shares,
    this.given,
    this.home,
    this.lastTab,
  });

  /// The bundle of a page the server served (the PC window): this origin's
  /// HTTP API, no Google session and no key to unlock.
  factory page(
    PageEnv page, {
    http.Client? client,
    Uri? base,
    DeskAlerts? alerts,
  }) {
    final shown = alerts ?? openDeskAlerts();
    final relay = HttpRelay(
      client: StepClient(client ?? EarlyClient(http.Client(), takeEarly)),
      base: base ?? Uri.base,
      csrf: page.csrf,
    );
    // The binding keeps the listener for as long as the page lives.
    AppLifecycleListener(
      onHide: () => relay.hidden.value = true,
      onShow: () => relay.hidden.value = false,
    );
    return AppServices(
      config: FirebaseConfig.compiled,
      auth: null,
      gate: null,
      relay: relay,
      sessions: relay.sessions,
      usage: relay,
      archive: ArchiveFeed(relay: relay, store: platformArchiveStore()),
      page: page,
      notes: shown == null ? null : DeskNotes(relay: relay, alerts: shown),
    );
  }

  /// Builds the production bundle for [config]; [store] replaces the
  /// keystore session (the emulator entry in `demo/` seeds the PC's).
  static Future<AppServices> open(
    FirebaseConfig config, {
    FirebaseCredentialStore? store,
  }) async {
    final start = LoadSteps.current?.track(Steps.start);
    // Restore the sync login a reinstall lost (crdt_sync_flutter 0.10.0), and
    // ask for all-files access once when the mirror is unavailable.
    await restoreSyncLogin();

    start?.at(LoadStep.device);
    final dev = await deviceId();

    final session =
        store ?? secureCredentialStore('todoimpl.firebase.credentials');
    final auth = RelayAuth(
      config: config,
      googleToken: ({required serverClientId}) async {
        final token = await googleIdToken(serverClientId: serverClientId);
        LoadTrack.current?.at(LoadStep.exchange);
        return token;
      },
      store: session,
    );
    final client = RtdbClient(
      layout: kTodoImplLayout,
      databaseUrl: config.databaseUrl,
      idToken: () {
        LoadTrack.current?.at(LoadStep.signIn);
        return auth.idToken();
      },
      httpClient: StepClient(http.Client()),
      sealRequired: true,
    );
    // One listen for every page: board, sessions and usage share the
    // request hub and the `rev` watcher.
    final stream = RtdbStream(client);
    final hub = RequestHub(stream, fullPath('requests'));
    final rev = revWatcher(stream, hub);
    // Offline-first (T2603): the last board, sessions, usage and card
    // details stay on disk.
    // The outbox and the add-task draft also live in the uninstall backup
    // (ac034412-0): a reinstall merges them back before the relay reads the
    // queue.
    start?.at(LoadStep.kept);
    final backup = sdcardBackup;
    final prefs = await SharedPreferences.getInstance();
    if (!kIsWeb && defaultTargetPlatform == TargetPlatform.android) {
      await place.open(prefs);
    }
    LoadTrack.onEnd = (StepTimes.here = StepTimes(prefs)).add;
    final local = PrefsLocalCopy(
      prefs,
      mirror: backup.writeOutbox,
      gap: kKeepGap,
    );
    // The binding keeps the listener for as long as the app lives.
    AppLifecycleListener(onHide: () => unawaited(local.flush()));
    final snaps = SnapReader(client, local: local);
    final live = RtdbBoardRelay(
      client: client,
      dev: dev,
      watch: hub.watch,
      moves: () => rev.changesOf('board'),
      // Without it the relay falls back to a never-emitting seam: merges
      // never refreshed (T2310).
      revOf: rev.changesOf,
      snaps: snaps,
    );
    final drafts = newTaskDrafts;
    start?.at(LoadStep.unsent);
    await backup.attach(local, switch (drafts) {
      final RawDrafts raw => raw,
      _ => null,
    });
    start?.done();
    final android = !kIsWeb && defaultTargetPlatform == TargetPlatform.android;
    late final OfflineRelay relay;
    final given = android ? GivenTasks() : null;
    final home = android ? HomeWidget(read: () => relay.fresh()) : null;
    relay = OfflineRelay(
      live,
      local,
      restored: backup.restored,
      onBoard: (board) {
        unawaited(given?.from(board));
        unawaited(home?.from(board));
      },
    );
    AppLifecycleListener(onHide: relay.hidden, onShow: relay.shown);
    return AppServices(
      config: config,
      auth: auth,
      gate: E2eGate(client: client),
      relay: relay,
      sessions: rtdbSessionsFeed(
        snaps: snaps,
        moves: rev.changesOf('sessions'),
      ),
      usage: RtdbUsageRelay(
        send: relay.send,
        read: ([rev]) => snaps.read('usage', known: rev),
        last: () => snaps.kept('usage'),
        moves: () => rev.changesOf('usage'),
        local: local,
      ),
      archive: ArchiveFeed(relay: relay, store: platformArchiveStore()),
      push: android
          ? PhonePush(
              put: (node) =>
                  client.put(fullPath('presence/clients/$dev'), node),
              login: () => wakeLogin(config, session),
            )
          : null,
      shares: android ? ShareIn() : null,
      given: given,
      home: home,
      lastTab: LastTab(prefs),
    );
  }

  /// Build-time identifiers.
  final FirebaseConfig config;

  /// The Firebase session (null on the PC page).
  final RelayAuth? auth;

  /// Opens the e2e key from the keystore passphrase (null on the PC page).
  final E2eGate? gate;

  /// The page the server served; null means the relay, sign-in and key.
  final PageEnv? page;

  /// The board's link to the PC (and every page's request sender).
  final BoardRelay relay;

  /// The sessions page's sessions feed (null: the page glyph).
  final SessionsFeed? sessions;

  /// Every note of the todo store (null in tests of the board alone).
  final ArchiveFeed? archive;

  /// Registers the phone for the board's pings (null: not on Android).
  final PhonePush? push;

  /// What other apps share into a new task (null: not on Android).
  final ShareIn? shares;

  /// Gives his manual work to his Tasks app (null: not on Android).
  final GivenTasks? given;

  /// Keeps the widget on his home screen (null: not on Android).
  final HomeWidget? home;

  /// The tab to open on (null: the PC page, whose address says it).
  final LastTab? lastTab;

  /// Raises the PC page's notifications (null: not in a browser that can).
  final DeskNotes? notes;

  /// The usage page's link to the PC (null in tests of the board alone).
  final UsageRelay? usage;
}

/// The phone's end of the board's pings (DOCS-native-app-relay-wake.md):
/// tells the PC that this phone wants them (`presence/clients`), and hands
/// kuhy's app-store the sign-in it reads them with. `Push.kt` draws them,
/// also while the app is not running.
library;

import 'dart:async';

import 'package:crdt_sync/crdt_sync.dart' show FirebaseCredentialStore;
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart' show AppLifecycleListener;
import 'package:permission_handler/permission_handler.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:todo_implementer/config/firebase_config.dart';
import 'package:todo_implementer/model/json.dart';

const _askedKey = 'todoimpl.notify_asked';

/// A tap on the notification, in the open app or the one that started it.
class AttentionTap extends ChangeNotifier {
  bool _waits = false;

  /// Whether a tap waits for the board page.
  bool get waits => _waits;

  /// Tells the pages; one that is not built yet asks [take].
  void tapped() {
    _waits = true;
    notifyListeners();
  }

  /// Whether a tap waits to be answered; true once for each tap.
  bool take() {
    final waits = _waits;
    _waits = false;
    return waits;
  }
}

/// What app-store signs in with to read the pings: [config]'s database as the
/// session in [store]; null while signed out.
Future<Map<String, String>?> wakeLogin(
  FirebaseConfig config,
  FirebaseCredentialStore store,
) async {
  final session = await store.load();
  if (session == null) return null;
  return {
    'api_key': config.apiKey,
    'database_url': config.databaseUrl,
    'refresh_token': session.refreshToken,
  };
}

/// Android's permission dialog.
Future<void> askNotifications() async => Permission.notification.request();

/// Registers this install for pings.
class PhonePush {
  /// Creates the link; [put] writes this install's `presence/clients` node,
  /// [login] reads what app-store signs in with.
  new({
    required this.put,
    required this.login,
    this.ask = askNotifications,
    this.channel = const MethodChannel('todoimpl/push'),
  });

  /// Writes the node.
  final Future<void> Function(Json node) put;

  /// The extras of the handover (`api_key`, `database_url`,
  /// `refresh_token`); null while signed out.
  final Future<Map<String, String>?> Function() login;

  /// Asks him to allow notifications.
  final Future<void> Function() ask;

  /// `MainActivity.kt`.
  final MethodChannel channel;

  /// Fires on a tap on the notification.
  final AttentionTap tap = AttentionTap();

  bool _started = false;

  /// Registers now, and again on every return to the app.
  /// Called once the key is open: nothing is written before.
  Future<void> start() async {
    if (_started) return;
    _started = true;
    channel.setMethodCallHandler((call) async {
      if (call.method == 'tap') tap.tapped();
    });
    try {
      if (await channel.invokeMethod<bool>('tapped') ?? false) tap.tapped();
    } on Object catch (e) {
      debugPrint('TodoImpl: did a tap start the app: $e');
    }
    // The binding keeps the listener for as long as the app lives.
    AppLifecycleListener(onResume: () => unawaited(announce()));
    final prefs = await SharedPreferences.getInstance();
    if (!(prefs.getBool(_askedKey) ?? false)) {
      await prefs.setBool(_askedKey, true);
      try {
        await ask();
      } on PlatformException catch (e) {
        debugPrint('TodoImpl: asking for notifications: $e');
      }
    }
    await announce();
  }

  /// Hands over the sign-in, then writes the node as it is now. A failure
  /// (offline) leaves the one the PC has; the next return to the app writes
  /// it.
  Future<void> announce() async {
    await _handOver();
    try {
      final client = await channel.invokeMapMethod<String, Object?>('client');
      if (client == null) return;
      await put({
        'platform': 'android',
        'app': client['app'],
        'build': client['build'],
        'seen': const {'.sv': 'timestamp'},
        'notify': client['notify'],
      });
    } on Object catch (e) {
      debugPrint('TodoImpl: not registered for notifications: $e');
    }
  }

  /// Gives app-store the sign-in; without an app-store that takes it the app
  /// works as before, only without notifications.
  Future<void> _handOver() async {
    try {
      final extras = await login();
      if (extras == null) return;
      final taken = await channel.invokeMethod<bool>('login', extras) ?? false;
      if (!taken) debugPrint('TodoImpl: app-store did not take the sign-in');
    } on Object catch (e) {
      debugPrint('TodoImpl: no sign-in for app-store: ${e.runtimeType}');
    }
  }
}

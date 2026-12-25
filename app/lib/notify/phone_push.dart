/// The phone's end of the board's pings (DOCS-native-app-relay-fcm.md,
/// "Notifications"): tells the PC where to send them (`presence/clients`).
/// `Push.kt` draws them, also while the app is not running.
library;

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart' show AppLifecycleListener;
import 'package:permission_handler/permission_handler.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:todo_implementer/model/json.dart';

const _askedKey = 'todoimpl.notify_asked';

/// A tap on the notification, in the open app or the one that started it.
class AttentionTap extends ChangeNotifier {
  bool _waits = false;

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

/// Android's permission dialog.
Future<void> askNotifications() async => Permission.notification.request();

/// Registers this install for pings.
class PhonePush {
  /// Creates the link; [put] writes this install's `presence/clients` node.
  new({
    required this.put,
    this.ask = askNotifications,
    this.channel = const MethodChannel('todoimpl/push'),
  });

  /// Writes the node.
  final Future<void> Function(Json node) put;

  /// Asks him to allow notifications.
  final Future<void> Function() ask;

  /// `MainActivity.kt`.
  final MethodChannel channel;

  /// Fires on a tap on the notification.
  final AttentionTap tap = AttentionTap();

  bool _started = false;

  /// Registers now, and again on every return to the app and on a new token.
  /// Called once the key is open: nothing is written before.
  Future<void> start() async {
    if (_started) return;
    _started = true;
    channel.setMethodCallHandler((call) async {
      if (call.method == 'tap') tap.tapped();
      if (call.method == 'token') await announce();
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

  /// Writes the node as it is now. A failure (offline, Firebase away) leaves
  /// the one the PC has; the next return to the app writes it.
  Future<void> announce() async {
    try {
      final client = await channel.invokeMapMethod<String, Object?>('client');
      if (client == null) return;
      await put({
        'platform': 'android',
        'app': client['app'],
        'build': client['build'],
        'seen': const {'.sv': 'timestamp'},
        'fcm': client['fcm'],
      });
    } on Object catch (e) {
      debugPrint('TodoImpl: not registered for notifications: $e');
    }
  }
}

import 'package:flutter/foundation.dart';

/// What a browser may say about showing notifications.
enum AlertPermission {
  /// Nobody asked yet, or the question was closed without an answer.
  unasked,

  /// They show.
  granted,

  /// They do not, and asking again does nothing.
  denied,
}

/// The browser's own notifications.
abstract interface class DeskAlerts {
  /// What the browser says now.
  AlertPermission get permission;

  /// Asks; only a tap may do it.
  Future<void> ask();

  /// Whether the page has the focus: it says by itself what changed.
  bool get watched;

  /// Shows one; a second with the same [tag] takes the place of the first. A
  /// click brings the page to the front and calls [onTap]. [onFail] when the
  /// browser could not draw it: LibreWolf on a PC without a notification
  /// daemon, unless `alerts.useSystemBackend` is off.
  void show({
    required String tag,
    required String title,
    required String body,
    required VoidCallback onTap,
    required VoidCallback onFail,
  });
}

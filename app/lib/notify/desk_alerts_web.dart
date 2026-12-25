import 'dart:js_interop';
import 'dart:js_interop_unsafe';

import 'package:flutter/foundation.dart';
import 'package:todo_implementer/notify/desk_alerts_base.dart';

export 'package:todo_implementer/notify/desk_alerts_base.dart';

@JS('Notification')
extension type _Note._(JSObject _) implements JSObject {
  external factory _Note(String title, _Options options);
  external static String get permission;
  external static JSPromise<JSString> requestPermission();
  external set onclick(JSFunction handler);
  external set onerror(JSFunction handler);
  external void close();
}

extension type _Options._(JSObject _) implements JSObject {
  external factory _Options({
    String body,
    String tag,
    String icon,
    bool renotify,
  });
}

@JS('document.hasFocus')
external bool _hasFocus();

@JS('window.focus')
external void _focus();

@JS('navigator.userAgent')
external String get _agent;

/// The browser's notifications; null in one without them (a page not served
/// over https or from this PC) and on Android, whose browsers have the class
/// but throw when a page makes one.
DeskAlerts? openDeskAlerts() =>
    globalContext.has('Notification') && !_agent.contains('Android')
    ? _BrowserAlerts()
    : null;

class _BrowserAlerts implements DeskAlerts {
  @override
  AlertPermission get permission => switch (_Note.permission) {
    'granted' => AlertPermission.granted,
    'denied' => AlertPermission.denied,
    _ => AlertPermission.unasked,
  };

  @override
  Future<void> ask() => _Note.requestPermission().toDart;

  @override
  bool get watched => _hasFocus();

  @override
  void show({
    required String tag,
    required String title,
    required String body,
    required VoidCallback onTap,
    required VoidCallback onFail,
  }) {
    final note = _Note(
      title,
      _Options(
        body: body,
        tag: tag,
        icon: '/icons/Icon-192.png',
        renotify: true,
      ),
    );
    note
      ..onerror = ((JSAny? _) => onFail()).toJS
      ..onclick = ((JSAny? _) {
        note.close();
        _focus();
        onTap();
      }).toJS;
  }
}

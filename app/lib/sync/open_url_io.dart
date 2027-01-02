import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';

/// Opens [url] in the phone's browser (`Links.kt`).
void openUrl(String url) => unawaited(_open(url));

Future<void> _open(String url) async {
  const channel = MethodChannel('todoimpl/link');
  try {
    if (await channel.invokeMethod<bool>('open', url) ?? false) return;
    debugPrint('TodoImpl: no app opens $url');
  } on Object catch (e) {
    debugPrint('TodoImpl: the link did not open: $e');
  }
}

/// What other apps share into the app (`Share.kt`): the board page opens the
/// new task form for it (DOCS-native-app.md, "You share an image into a new
/// task").
library;

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';

/// One share: a screenshot, some photos, a text, or a file.
@immutable
class Shared {
  /// A share.
  const new({this.text = '', this.files = const [], this.unread = false});

  /// The share as `Share.kt` hands it over.
  new read(Map<String, Object?> raw)
    : this(
        text: raw['text'] as String? ?? '',
        files: [
          for (final f in (raw['files'] as List?) ?? const <Object?>[])
            if (f case {
              'name': final String name,
              'bytes': final Uint8List bytes,
            })
              (name, bytes),
        ],
        unread: raw['unread'] == true,
      );

  /// The text; empty when only files came.
  final String text;

  /// Each file's name and bytes, a picture as small as Attach makes it.
  final List<(String, Uint8List)> files;

  /// Whether the other app offered something that could not be read.
  final bool unread;
}

/// The shares no form has taken yet.
class ShareIn extends ChangeNotifier {
  /// Listens to [channel] once [start] ran.
  new({this.channel = const MethodChannel('todoimpl/share')});

  /// `Share.kt`.
  final MethodChannel channel;

  final List<Shared> _waiting = [];
  bool _started = false;

  /// Whether a share waits for a form.
  bool get waits => _waiting.isNotEmpty;

  /// The shares that wait, oldest first; each is given once.
  List<Shared> take() {
    final all = [..._waiting];
    _waiting.clear();
    return all;
  }

  /// Fetches the share that started the app, and from now on each new one.
  Future<void> start() async {
    if (_started) return;
    _started = true;
    channel.setMethodCallHandler((call) async {
      if (call.method == 'shared') await _fetch();
    });
    await _fetch();
  }

  Future<void> _fetch() async {
    try {
      while (true) {
        final raw = await channel.invokeMapMethod<String, Object?>('take');
        if (raw == null) return;
        _waiting.add(Shared.read(raw));
        notifyListeners();
      }
    } on Object catch (e) {
      debugPrint('TodoImpl: no share taken: $e');
    }
  }
}

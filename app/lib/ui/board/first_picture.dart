import 'dart:async';

import 'package:flutter/widgets.dart';

/// Holds back the page's first picture until it shows the board, the session
/// list, or the card its link names with its session read: drawing the loader,
/// the board and an empty card first cost a new browser 0.4 s of the 1 s a load
/// may take (DOCS-page-load.md).
class FirstPicture {
  Timer? _cap;
  Completer<void> _drawn = Completer();

  /// Ends after the first frame that [hold] let through: until then the page
  /// keeps the server's picture (`holdPage`).
  Future<void> get drawn => _drawn.future;

  /// Draws nothing until [show], for 0.4 s at the longest: a slow PC still
  /// gets its loader. With [still] the reader sees the server's picture of the
  /// page meanwhile, which a loader would only replace: then up to 3 s.
  void hold({bool still = false}) {
    if (_cap != null) return;
    _drawn = Completer();
    WidgetsBinding.instance.deferFirstFrame();
    _cap = Timer(Duration(milliseconds: still ? 3000 : 400), show);
  }

  /// Draws from now on.
  void show() {
    final cap = _cap;
    if (cap == null) return;
    cap.cancel();
    _cap = null;
    WidgetsBinding.instance.allowFirstFrame();
    unawaited(WidgetsBinding.instance.endOfFrame.then(_drawn.complete));
  }
}

/// The one of this page; [FirstPicture.hold] is called by `main` only.
final firstPicture = FirstPicture();

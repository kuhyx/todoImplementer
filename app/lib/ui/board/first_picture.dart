import 'dart:async';

import 'package:flutter/widgets.dart';

/// Holds back the page's first picture until it shows the board, or the card
/// its link names with its session read: drawing the loader, the board and an
/// empty card first cost a new browser 0.4 s of the 1 s a load may take
/// (DOCS-page-load.md).
class FirstPicture {
  Timer? _cap;

  /// Draws nothing until [show], for [most] at the longest: a slow PC still
  /// gets its loader.
  void hold({Duration most = const Duration(milliseconds: 400)}) {
    if (_cap != null) return;
    WidgetsBinding.instance.deferFirstFrame();
    _cap = Timer(most, show);
  }

  /// Draws from now on.
  void show() {
    final cap = _cap;
    if (cap == null) return;
    cap.cancel();
    _cap = null;
    WidgetsBinding.instance.allowFirstFrame();
  }
}

/// The one of this page; [FirstPicture.hold] is called by `main` only.
final firstPicture = FirstPicture();

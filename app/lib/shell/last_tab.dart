/// The tab he used last: the phone's app opens on it again (kuhy, 2026-12-29).
library;

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// The kept page of the shell and column of the board.
class LastTab {
  /// Creates the memory.
  const new(this._prefs);

  static const _page = 'todoimpl.last_page';
  static const _column = 'todoimpl.last_column';

  final SharedPreferences _prefs;

  /// The page, as `ShellPage.key`; null before the first pick.
  String? get page => _prefs.getString(_page);

  /// The column's id; null before the first pick.
  String? get column => _prefs.getString(_column);

  /// Keeps the page he turned to.
  void keepPage(String key) => unawaited(_prefs.setString(_page, key));

  /// Keeps the column he turned to.
  void keepColumn(String id) => unawaited(_prefs.setString(_column, id));
}

/// A tap from outside that turns the app to the board, and there to one
/// column when it names one.
class BoardTap extends ChangeNotifier {
  String? _column;

  /// Whether a column waits for the board page.
  bool get waits => _column != null;

  /// Tells the shell and the board; a board that is not built yet asks [take].
  void tapped(String column) {
    _column = column;
    notifyListeners();
  }

  /// The column to show; a tap gives it once.
  String? take() {
    final column = _column;
    _column = null;
    return column;
  }
}

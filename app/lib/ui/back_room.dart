/// Room for the back button `AppPage` floats where the system has none.
library;

import 'package:design_system/design_system.dart';
import 'package:flutter/foundation.dart';
import 'package:material_ui/material_ui.dart';

/// At the end of a page's bottom row, so the floating back button lies beside
/// the row and not over its last button.
Widget backRoom() => SizedBox(
  width: kIsWeb || defaultTargetPlatform != TargetPlatform.android
      ? AppPage.room.bottom
      : 0,
);

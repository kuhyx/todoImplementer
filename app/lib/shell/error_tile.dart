/// What a widget that throws while building shows instead of Flutter's
/// release-mode grey box (460be3e7: kuhy saw a grey board and nothing said
/// why). The tile is the app's error glyph; its label holds the error, and
/// a long press copies it so it can be pasted into a note.
library;

import 'package:design_system/design_system.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/ui/shade.dart';

/// The error text the tile carries: the exception, then the widget that
/// threw it when Flutter knows it.
String errorText(FlutterErrorDetails details) {
  final where = details.context?.toDescription();
  final what = details.exceptionAsString();
  return where == null || where.isEmpty ? what : '$what ($where)';
}

/// The tile drawn in place of a widget whose build threw [details].
class ErrorTile extends StatelessWidget {
  /// Creates the tile.
  const new(this.details, {super.key});

  /// The error that replaced the widget.
  final FlutterErrorDetails details;

  @override
  Widget build(BuildContext context) {
    final text = errorText(details);
    // The fill is inside the tap: it makes the whole tile take the long press.
    return AppTap(
      key: const Key('build-error'),
      onTap: null,
      onLongPress: () => Clipboard.setData(ClipboardData(text: text)),
      child: ColoredBox(
        color: context.shade(AppPalette.ink),
        child: Center(
          child: Icon(
            Icons.error_outline,
            size: AppSpacing.xxl * 2,
            color: context.tone(Tone.danger),
            semanticLabel: text,
          ),
        ),
      ),
    );
  }
}

/// Makes every build error draw an [ErrorTile] (called once from `main`).
void installErrorTile() {
  ErrorWidget.builder = ErrorTile.new;
}

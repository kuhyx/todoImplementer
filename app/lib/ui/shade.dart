import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';

/// The app's colours were named for the dark theme; this reads each one from
/// the theme in use, so the light theme draws it too.
extension Shade on BuildContext {
  /// [dark], or the colour that plays its part in the light theme.
  Color shade(Color dark) {
    final scheme = Theme.of(this).colorScheme;
    return switch (dark) {
      AppPalette.textOnDark => scheme.onSurface,
      AppPalette.mutedOnDark => scheme.onSurfaceVariant,
      AppPalette.ink => scheme.surface,
      AppPalette.inkRaised1 => scheme.surfaceContainer,
      AppPalette.inkRaised2 => scheme.surfaceContainerHighest,
      AppPalette.lineDark => scheme.outline,
      _ => dark,
    };
  }
}

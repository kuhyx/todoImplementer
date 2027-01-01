import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';

/// A part a colour plays. It is not a colour, so nothing can draw one without
/// asking the theme in use first: the dark shade is not readable on paper.
enum Tone {
  /// Body text and plain icons.
  text,

  /// Text and icons of less weight.
  muted,

  /// What is on, picked or live.
  accent,

  /// Neutral emphasis.
  info,

  /// Done or within budget.
  success,

  /// Wants a look.
  warning,

  /// Failed or destructive.
  danger,
}

/// Reads colours from the theme in use.
extension Shade on BuildContext {
  /// The colour of [tone] in the theme in use.
  Color tone(Tone tone) {
    final scheme = Theme.of(this).colorScheme;
    return switch (tone) {
      Tone.text => scheme.onSurface,
      Tone.muted => scheme.onSurfaceVariant,
      Tone.accent => scheme.primary,
      Tone.info => statusColors.info,
      Tone.success => statusColors.success,
      Tone.warning => statusColors.warning,
      Tone.danger => statusColors.danger,
    };
  }

  /// [tone], or null where the part takes the theme's own colour.
  Color? maybeTone(Tone? tone) => tone == null ? null : this.tone(tone);

  /// [dark], a surface colour of the dark theme, or the one that plays its part
  /// in the theme in use.
  Color shade(Color dark) {
    final scheme = Theme.of(this).colorScheme;
    return switch (dark) {
      AppPalette.ink => scheme.surface,
      AppPalette.inkRaised1 => scheme.surfaceContainer,
      AppPalette.inkRaised2 => scheme.surfaceContainerHighest,
      AppPalette.lineDark => scheme.outline,
      _ => dark,
    };
  }
}

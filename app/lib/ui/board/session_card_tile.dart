/// One of kuhy's own Claude Code sessions on the board (DOCS-term.md, "His
/// own sessions"): its title, its project and a terminal glyph, with the
/// server's kind as a glyph (working, needs you, finished). Tapping it
/// opens the session on the Sessions page, where Send, New session, Move
/// to board and Delete live.
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/ui/sessions/device_glyph.dart';

/// Glyph of a session card's kind.
IconData sessionKindIcon(String kind) => switch (kind) {
  'working' => Icons.autorenew,
  'needs' => Icons.priority_high,
  _ => Icons.check_circle_outline,
};

/// Tone of a session card's kind.
Color sessionKindTone(String kind) => switch (kind) {
  'working' => AppPalette.info,
  'needs' => AppPalette.warning,
  _ => AppPalette.mutedOnDark,
};

/// Screen-reader name of a session card's kind.
String sessionKindName(String kind) => switch (kind) {
  'working' => 'working',
  'needs' => 'needs you',
  'done' => 'done',
  _ => 'says done',
};

/// The grid cell of one session card.
class SessionCardTile extends StatelessWidget {
  /// Creates the tile.
  const new({required this.session, required this.onOpen, super.key});

  /// The session.
  final BoardSession session;

  /// Opens it on the Sessions page.
  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context) {
    final tone = sessionKindTone(session.kind);
    return Semantics(
      button: true,
      label: [
        'Terminal session',
        sessionKindName(session.kind),
        session.title,
        session.current,
        session.device ?? session.terminal ?? 'not running',
      ].where((t) => t.isNotEmpty).join('. '),
      excludeSemantics: true,
      child: Material(
        color: AppPalette.inkRaised1,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(AppRadius.md),
          side: BorderSide(color: tone, width: 2),
        ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: onOpen,
          child: Padding(
            padding: const EdgeInsets.all(AppSpacing.sm),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Expanded(
                  child: Text(
                    session.title.isEmpty
                        ? session.id.substring(0, 8)
                        : session.title,
                    maxLines: 4,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      color: AppPalette.textOnDark,
                      fontSize: AppTextSize.label,
                    ),
                  ),
                ),
                if (session.project.isNotEmpty)
                  Text(
                    session.project,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      color: AppPalette.mutedOnDark,
                      fontSize: AppTextSize.caption,
                    ),
                  ),
                const SizedBox(height: AppSpacing.xs),
                Row(
                  children: [
                    Icon(
                      sessionKindIcon(session.kind),
                      key: ValueKey('session-kind-${session.kind}'),
                      size: AppTextSize.body,
                      color: tone,
                    ),
                    const Spacer(),
                    if (session.device case final device?)
                      DeviceGlyph(device)
                    else
                      Icon(
                        Icons.terminal,
                        size: AppTextSize.body,
                        color: session.terminal == null
                            ? AppPalette.lineDark
                            : AppPalette.mutedOnDark,
                      ),
                  ],
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

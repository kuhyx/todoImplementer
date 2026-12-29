/// One of kuhy's own Claude Code sessions on the board (DOCS-term.md, "His
/// own sessions"): its title, its project and a terminal glyph, with the
/// server's kind as a glyph (working, needs you, finished). Tapping it
/// opens the session on the Sessions page, where Send, New session, Move
/// to board and Delete live.
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/board/file_buttons.dart';
import 'package:todo_implementer/ui/board/tile_age.dart';
import 'package:todo_implementer/ui/sessions/device_glyph.dart';
import 'package:todo_implementer/ui/shade.dart';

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
  const new({
    required this.session,
    required this.onOpen,
    this.relay,
    super.key,
  });

  /// The session.
  final BoardSession session;

  /// Opens it on the Sessions page.
  final VoidCallback onOpen;

  /// Opens the file it made.
  final BoardRelay? relay;

  @override
  Widget build(BuildContext context) {
    final tone = context.shade(sessionKindTone(session.kind));
    final file = MadeFile.ofSession(relay, session);
    final asks = session.kind == 'needs' && session.current.isNotEmpty;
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
      customSemanticsActions: file?.spoken,
      child: AppCard(
        onTap: onOpen,
        padding: const EdgeInsets.all(AppSpacing.sm),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(
              child: Text(
                session.title.isEmpty
                    ? session.id.substring(0, 8)
                    : session.title,
                maxLines: asks ? 2 : 4,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  color: context.shade(AppPalette.textOnDark),
                  fontSize: AppTextSize.label,
                ),
              ),
            ),
            // what it waits for: a card in Needs you with no reason looked
            // like one that still works (kuhy, 2026-12-29)
            if (asks)
              Flexible(
                flex: 2,
                child: Text(
                  session.current,
                  key: const Key('session-asks'),
                  maxLines: 5,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    color: context.shade(AppPalette.mutedOnDark),
                    fontSize: AppTextSize.caption,
                  ),
                ),
              ),
            if (session.project.isNotEmpty)
              Text(
                session.project,
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  color: context.shade(AppPalette.mutedOnDark),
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
                if (file != null) FileButtons(file: file, small: true),
                TileAge(session.updated),
                if (session.device case final device?)
                  DeviceGlyph(device)
                else
                  Icon(
                    Icons.terminal,
                    size: AppTextSize.body,
                    color: session.terminal == null
                        ? context.shade(AppPalette.lineDark)
                        : context.shade(AppPalette.mutedOnDark),
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

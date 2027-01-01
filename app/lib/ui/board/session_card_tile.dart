/// One of kuhy's own Claude Code sessions on the board (DOCS-term.md, "His
/// own sessions"): its title, its project and a terminal glyph, with the
/// server's kind as a glyph (working, needs you, finished). Tapping it
/// opens the session on the Sessions page, where Send, New session, Move
/// to board and Delete live. One that says it is done has its Done right on
/// the tile (1d81e680-0: "i would like to click done on them").
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/board/file_buttons.dart';
import 'package:todo_implementer/ui/board/step_line.dart';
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
  'needs' => 'waiting',
  'done' => 'done',
  _ => 'finished',
};

/// The grid cell of one session card.
class SessionCardTile extends StatelessWidget {
  /// Creates the tile.
  const new({
    required this.session,
    required this.onOpen,
    this.onDone,
    this.relay,
    super.key,
  });

  /// The session.
  final BoardSession session;

  /// Opens it on the Sessions page.
  final VoidCallback onOpen;

  /// Marks it done; offered while it says it is done.
  final VoidCallback? onDone;

  /// Opens the file it made.
  final BoardRelay? relay;

  /// The finger's area of Done, in the tile's corner: its glyph and word are
  /// far smaller.
  static const _doneArea = Size(72, 48);

  /// The room of the two small [FileButtons] in the row.
  static const _fileButtons = Size(
    2 * (AppTextSize.body + 2 * AppSpacing.xs),
    AppTextSize.body,
  );

  @override
  Widget build(BuildContext context) {
    final done = session.kind == 'finished' ? onDone : null;
    final tone = context.shade(
      done == null ? sessionKindTone(session.kind) : AppPalette.info,
    );
    final file = MadeFile.ofSession(relay, session);
    final fileButtons = file == null
        ? null
        : FileButtons(file: file, small: true);
    final fileSpot = LayerLink();
    final asks = session.kind == 'needs' && session.current.isNotEmpty;
    final tile = Semantics(
      button: true,
      label: [
        'Terminal session',
        sessionKindName(session.kind),
        session.name,
        session.current,
        if (session.step case final step?) stepWords(step),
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
                session.name.isEmpty
                    ? session.id.substring(0, 8)
                    : session.name,
                maxLines: asks || session.step != null ? 2 : 4,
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
            if (session.step == null && session.project.isNotEmpty)
              Text(
                session.project,
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  color: context.shade(AppPalette.mutedOnDark),
                  fontSize: AppTextSize.caption,
                ),
              ),
            if (session.step case final step?) StepLine(step),
            const SizedBox(height: AppSpacing.xs),
            Row(
              children: [
                Icon(
                  sessionKindIcon(session.kind),
                  key: ValueKey('session-kind-${session.kind}'),
                  size: AppTextSize.body,
                  color: tone,
                ),
                if (done != null)
                  Flexible(
                    child: Padding(
                      padding: const EdgeInsets.only(left: AppSpacing.xs),
                      child: Text(
                        'Done',
                        softWrap: false,
                        overflow: TextOverflow.fade,
                        style: TextStyle(
                          color: tone,
                          fontSize: AppTextSize.caption,
                        ),
                      ),
                    ),
                  ),
                TileRepo(session.step == null ? '' : session.project),
                if (fileButtons != null)
                  if (done == null)
                    fileButtons
                  else
                    CompositedTransformTarget(
                      link: fileSpot,
                      child: SizedBox.fromSize(size: _fileButtons),
                    ),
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
    if (done == null) return tile;
    return Stack(
      fit: StackFit.passthrough,
      children: [
        tile,
        Positioned(
          left: 0,
          bottom: 0,
          width: _doneArea.width,
          height: _doneArea.height,
          child: AppTap(
            key: ValueKey('session-done-${session.id}'),
            label: 'Done',
            onTap: done,
            child: const SizedBox.expand(),
          ),
        ),
        // over Done's area: in a full row it reaches them, and a tap on the
        // file must never mark the session (the tile speaks them already)
        if (fileButtons != null)
          Positioned(
            left: 0,
            top: 0,
            child: CompositedTransformFollower(
              link: fileSpot,
              showWhenUnlinked: false,
              child: ExcludeSemantics(child: fileButtons),
            ),
          ),
      ],
    );
  }
}

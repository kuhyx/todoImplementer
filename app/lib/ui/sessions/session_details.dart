/// The top of a session's sheet: status, the continue glyph, the shown
/// title (a continuation's root title), the failure glyph of the last phone
/// or page turn (a tap shows its reason), Claude Code's own name
/// (`cont-auto-<id>`), cwd and id, and the link to the continuation.
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/sessions.dart';
import 'package:todo_implementer/ui/board/glyphs.dart' show tapTip;
import 'package:todo_implementer/ui/sessions/session_glyphs.dart';
import 'package:todo_implementer/ui/shade.dart';

/// The details block of [session].
class SessionDetails extends StatelessWidget {
  /// Creates the block.
  const new({required this.session, this.onOpen, super.key});

  /// The session.
  final Session session;

  /// Opens another session's sheet (the continuation link).
  final void Function(String id)? onOpen;

  @override
  Widget build(BuildContext context) {
    final s = session;
    final next = s.continuedBy;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        _header(context, s),
        if (s.name.isNotEmpty)
          _line(
            context,
            Icons.badge_outlined,
            s.name,
            key: const Key('session-name'),
          ),
        _line(context, Icons.folder_outlined, s.cwd),
        _line(context, Icons.link, s.id),
        if (next != null) _continuation(next),
      ],
    );
  }

  Widget _header(BuildContext context, Session s) => Row(
    children: [
      Icon(
        statusIcon(s.status),
        color: context.shade(statusTone(s.status)),
        semanticLabel: statusName(s.status),
      ),
      if (s.continues != null)
        Icon(
          kContinueIcon,
          key: const Key('sheet-continues'),
          color: context.shade(AppPalette.mutedOnDark),
          semanticLabel: spoken['continues'],
        ),
      const SizedBox(width: AppSpacing.sm),
      Expanded(
        child: Text(
          s.shownTitle,
          maxLines: 2,
          overflow: TextOverflow.ellipsis,
          style: const TextStyle(fontSize: AppTextSize.subtitle),
        ),
      ),
      if (s.turnFailed)
        tapTip(
          s.turn?.reason ?? '',
          key: const Key('sheet-turn-failed'),
          Icon(
            Icons.error_outline,
            color: AppPalette.danger,
            semanticLabel: '${spoken['failed']}: ${s.turn?.reason ?? ''}',
          ),
        ),
    ],
  );

  /// The link to the session this one went on in.
  Widget _continuation(SessionRef next) => Align(
    alignment: Alignment.centerLeft,
    child: TextButton.icon(
      key: const Key('session-continued-by'),
      onPressed: onOpen == null ? null : () => onOpen!(next.id),
      icon: Icon(Icons.redo, semanticLabel: spoken['continued']),
      label: Text(
        next.title.isEmpty ? next.id.split('-').first : next.title,
        maxLines: 1,
        overflow: TextOverflow.ellipsis,
      ),
    ),
  );

  Widget _line(BuildContext context, IconData icon, String text, {Key? key}) =>
      Padding(
        key: key,
        padding: const EdgeInsets.only(top: AppSpacing.xs),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(
              icon,
              size: AppTextSize.body,
              color: context.shade(AppPalette.mutedOnDark),
            ),
            const SizedBox(width: AppSpacing.sm),
            Expanded(
              child: SelectableText(
                text,
                maxLines: 1,
                style: const TextStyle(
                  fontSize: AppTextSize.caption,
                  fontFamily: 'monospace',
                ),
              ),
            ),
          ],
        ),
      );
}

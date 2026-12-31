/// One note in the grid: its title and repo, the status and priority glyphs
/// and when it last changed. A tap opens it.
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/archive.dart';
import 'package:todo_implementer/ui/archive/archive_glyphs.dart';
import 'package:todo_implementer/ui/board/priority_picker.dart'
    show priorityIcon;
import 'package:todo_implementer/ui/shade.dart';

/// The grid cell of one note.
class ArchiveTile extends StatelessWidget {
  /// Creates the tile.
  const new({
    required this.note,
    required this.age,
    required this.onOpen,
    super.key,
  });

  /// The note.
  final ArchiveNote note;

  /// Compact time since its last change ('' when unknown).
  final String age;

  /// Opens the note.
  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context) {
    final muted = context.shade(AppPalette.mutedOnDark);
    final small = TextStyle(color: muted, fontSize: AppTextSize.caption);
    return Semantics(
      button: true,
      label: [note.title, note.repo, note.status, note.priority].join('. '),
      excludeSemantics: true,
      child: AppCard(
        onTap: onOpen,
        padding: const EdgeInsets.all(AppSpacing.sm),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(
              child: Text(
                note.title,
                maxLines: 4,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  color: note.open
                      ? context.shade(AppPalette.textOnDark)
                      : muted,
                  fontSize: AppTextSize.label,
                ),
              ),
            ),
            Text(
              note.repo.split('/').last,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: small,
            ),
            const SizedBox(height: AppSpacing.xs),
            Row(
              spacing: AppSpacing.xs,
              children: [
                Icon(
                  noteIcon(note.status),
                  size: AppTextSize.body,
                  color: context.shade(noteTone(note.status)),
                ),
                Icon(
                  priorityIcon(note.priority),
                  size: AppTextSize.body,
                  color: muted,
                ),
                const Spacer(),
                Text(age, style: small),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

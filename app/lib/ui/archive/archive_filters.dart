/// The Notes page's filters that do not fit its toolbar: repo, priority and
/// "only what I wrote". Every change applies at once.
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/archive.dart';
import 'package:todo_implementer/ui/archive/archive_spoken.dart';
import 'package:todo_implementer/ui/board/priority_picker.dart'
    show priorityIcon;
import 'package:todo_implementer/ui/shade.dart';

/// The filter sheet.
class ArchiveFilters extends StatefulWidget {
  /// Creates the sheet.
  const new({
    required this.all,
    required this.query,
    required this.onChanged,
    super.key,
  });

  /// Every note (for the list of repos).
  final List<ArchiveNote> all;

  /// The query when the sheet opened.
  final ArchiveQuery query;

  /// A new query.
  final ValueChanged<ArchiveQuery> onChanged;

  @override
  State<ArchiveFilters> createState() => _ArchiveFiltersState();
}

class _ArchiveFiltersState extends State<ArchiveFilters> {
  late ArchiveQuery _q = widget.query;
  late final List<String> _repos = {
    for (final n in widget.all)
      if (n.repo.isNotEmpty) n.repo,
  }.toList()..sort();

  void _set(ArchiveQuery next) {
    setState(() => _q = next);
    widget.onChanged(next);
  }

  @override
  Widget build(BuildContext context) => SafeArea(
    child: Padding(
      padding: const EdgeInsets.fromLTRB(
        AppSpacing.md,
        0,
        AppSpacing.md,
        AppSpacing.md,
      ),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          _row(
            Icons.folder_outlined,
            'repo',
            AppMenuField<String>(
              key: const Key('archive-repo'),
              tooltip: 'repo',
              initialValue: _q.repo,
              items: [
                const DropdownMenuItem(
                  value: '',
                  child: Icon(Icons.select_all),
                ),
                for (final r in _repos)
                  DropdownMenuItem(value: r, child: Text(r)),
              ],
              onChanged: (r) => _set(_q.copyWith(repo: r)),
            ),
          ),
          _row(
            Icons.flag_outlined,
            'priority',
            SegmentedButton<String?>(
              key: const Key('archive-priority'),
              showSelectedIcon: false,
              segments: [
                for (final p in <String?>[null, ...kNotePriorities])
                  ButtonSegment(
                    value: p,
                    icon: Icon(
                      p == null ? Icons.select_all : priorityIcon(p),
                      semanticLabel: p ?? spoken['all'],
                    ),
                  ),
              ],
              selected: {_q.priority},
              onSelectionChanged: (s) =>
                  _set(_q.copyWith(priority: () => s.single)),
            ),
          ),
          _row(
            Icons.person_outline,
            'mine',
            Align(
              alignment: Alignment.centerLeft,
              child: Checkbox(
                key: const Key('archive-mine'),
                value: _q.mine,
                onChanged: (on) => _set(_q.copyWith(mine: on)),
              ),
            ),
          ),
        ],
      ),
    ),
  );

  Widget _row(IconData icon, String id, Widget control) => Semantics(
    label: spoken[id],
    child: Padding(
      padding: const EdgeInsets.symmetric(vertical: AppSpacing.xs),
      child: Row(
        children: [
          Icon(icon, color: context.shade(AppPalette.mutedOnDark)),
          const SizedBox(width: AppSpacing.md),
          Expanded(child: control),
        ],
      ),
    ),
  );
}

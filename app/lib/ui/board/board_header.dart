/// The status strip of the board (beside the search row when wide): health
/// glyphs (stale board, overage alert, API
/// key, plan limit), running slots, the plan and credits rings beside the
/// temporary default model's button (`override_sheet.dart`) and the
/// free-credits switch, copy-errors and refresh; then the search field and the repo and sort pickers. Every
/// server sentence is screen-reader text only (textgate).
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/board_view.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/ui/board/free_chips.dart';
import 'package:todo_implementer/ui/board/glyphs.dart';
import 'package:todo_implementer/ui/board/override_sheet.dart';
import 'package:todo_implementer/ui/board/usage_gauges.dart';
import 'package:todo_implementer/ui/board/usage_week.dart';
import 'package:todo_implementer/ui/shade.dart';
import 'package:todo_implementer/ui/sort_row.dart';

/// Status glyphs and global switches.
class StatusStrip extends StatelessWidget {
  /// Creates the strip.
  const new({
    required this.board,
    required this.errors,
    required this.onCredits,
    required this.onOverride,
    required this.onRefresh,
    required this.onCopyErrors,
    this.usage,
    this.planWeeks,
    this.onGateway,
    super.key,
  });

  /// The board.
  final Board board;

  /// The newest `usage` node (plan windows), if read.
  final Json? usage;

  /// Reads the plan weeks before this one.
  final ReadPlanWeeks? planWeeks;

  /// Opens the gateway panel; null shows no button.
  final VoidCallback? onGateway;

  /// Failures recorded this session.
  final int errors;

  /// Turns the credits fallback on or off.
  final ValueChanged<bool> onCredits;

  /// Sets the temporary default model and effort of every card.
  final OverridePick onOverride;

  /// Asks the worker to republish.
  final VoidCallback onRefresh;

  /// Copies the failures to the clipboard.
  final VoidCallback onCopyErrors;

  @override
  Widget build(BuildContext context) {
    final b = board;
    final keyColor = b.apiKeyLevel == 'error' ? Tone.danger : Tone.warning;
    return Row(
      children: [
        if (b.error case final e?)
          Icon(
            Icons.cloud_off,
            color: context.tone(Tone.danger),
            semanticLabel: e,
          ),
        if (b.alert case final a?)
          Icon(
            Icons.money_off,
            color: context.tone(Tone.danger),
            semanticLabel: a,
          ),
        if (b.apiKeyLevel != 'ok')
          Icon(
            Icons.key_off,
            color: context.tone(keyColor),
            semanticLabel: b.apiKeyText,
          ),
        if (b.limitActive)
          Icon(Icons.hourglass_bottom, color: context.tone(Tone.warning)),
        Badge.count(
          count: b.slotsUsed,
          isLabelVisible: b.slotsUsed > 0,
          child: const Icon(Icons.memory),
        ),
        Expanded(child: FreeChips(usage: usage)),
        if (errors > 0)
          IconButton(
            key: const Key('copy-errors'),
            tooltip: 'errors',
            onPressed: onCopyErrors,
            icon: Badge.count(
              count: errors,
              child: const Icon(Icons.bug_report_outlined),
            ),
          ),
        if (onGateway case final open?)
          GatewayButton(usage: usage, onTap: open),
        UsageGauges(board: b, usage: usage, planWeeks: planWeeks),
        if (b.runOverride case final now?)
          OverrideButton(value: now, onPick: onOverride),
        Checkbox(
          key: const Key('credits'),
          semanticLabel: 'Use credits',
          value: b.creditsEnabled,
          onChanged: (on) => onCredits(on!),
        ),
        IconButton(
          key: const Key('refresh'),
          tooltip: 'refresh',
          onPressed: onRefresh,
          icon: const Icon(Icons.refresh),
        ),
      ],
    );
  }
}

/// Opens the status strip where the search row has no room for it; its colour
/// tells that something there is wrong.
class StatusButton extends StatelessWidget {
  /// Creates the button.
  const new({
    required this.board,
    required this.errors,
    required this.open,
    required this.onPressed,
    super.key,
  });

  /// The board.
  final Board board;

  /// Failures recorded this session.
  final int errors;

  /// Whether the strip is shown.
  final bool open;

  /// Shows or hides the strip.
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    final b = board;
    final bad =
        errors > 0 ||
        b.error != null ||
        b.alert != null ||
        b.apiKeyLevel == 'error';
    final warn = b.apiKeyLevel != 'ok' || b.limitActive;
    return IconButton(
      key: const Key('status'),
      tooltip: 'status',
      isSelected: open,
      onPressed: onPressed,
      icon: Badge.count(
        count: b.slotsUsed,
        isLabelVisible: !open && b.slotsUsed > 0,
        child: Icon(
          Icons.memory,
          color: context.maybeTone(
            bad
                ? Tone.danger
                : warn
                ? Tone.warning
                : null,
          ),
        ),
      ),
    );
  }
}

/// Search, repo filter and sort.
class Toolbar extends StatelessWidget {
  /// Creates the toolbar.
  const new({
    required this.board,
    required this.state,
    required this.sort,
    required this.onChanged,
    this.onNewTask,
    super.key,
  });

  /// Opens the new-task sheet.
  final VoidCallback? onNewTask;

  /// The board (for the repo list).
  final Board board;

  /// Current selection.
  final ViewState state;

  /// The order the shown column stands in, picked or its own.
  final BoardSort sort;

  /// Reports a new selection.
  final ValueChanged<ViewState> onChanged;

  @override
  Widget build(BuildContext context) => Row(
    children: [
      Expanded(
        child: TextField(
          key: const Key('search'),
          decoration: const InputDecoration(prefixIcon: Icon(Icons.search)),
          onChanged: (q) => onChanged(state.copyWith(query: q)),
        ),
      ),
      PopupMenuButton<String>(
        key: const Key('repo'),
        tooltip: 'repo',
        icon: Icon(
          Icons.filter_list,
          color: context.maybeTone(state.repo.isEmpty ? null : Tone.accent),
        ),
        onSelected: (r) => onChanged(state.copyWith(repo: r)),
        itemBuilder: (_) => [
          for (final (value, count) in repoOptions(board))
            PopupMenuItem(
              value: value,
              child: _RepoRow(value: value, count: count),
            ),
        ],
      ),
      PopupMenuButton<BoardSort>(
        key: const Key('sort'),
        tooltip: 'sort',
        icon: Icon(sortIcon(sort)),
        onSelected: (s) => onChanged(state.copyWith(sort: s)),
        itemBuilder: (_) => [
          for (final s in BoardSort.values)
            PopupMenuItem(
              value: s,
              child: SortRow(
                icon: sortIcon(s),
                word: sortWord(s),
                picked: s == sort,
              ),
            ),
        ],
      ),
      if (onNewTask case final add?)
        IconButton(
          key: const Key('new-task'),
          tooltip: 'new',
          icon: const Icon(Icons.add_task, semanticLabel: 'Add'),
          onPressed: add,
        ),
    ],
  );
}

class _RepoRow extends StatelessWidget {
  const new({required this.value, required this.count});

  final String value;
  final int count;

  @override
  Widget build(BuildContext context) => Row(
    children: [
      if (value.isEmpty)
        const Icon(Icons.select_all)
      else if (value == yours)
        const Icon(Icons.person_outline)
      else if (value == suggested) ...[
        const SuggestedMark(),
        const SizedBox(width: AppSpacing.sm),
        const Text('Suggested'),
      ] else
        Text(value.split('/').last),
      const Spacer(),
      Text('$count', style: TextStyle(color: context.tone(Tone.muted))),
    ],
  );
}

/// The five column tabs: glyph and visible-card count each.
class ColumnTabs extends StatelessWidget {
  /// Creates the tabs.
  const new({
    required this.view,
    required this.active,
    required this.onPick,
    this.strips = false,
    super.key,
  });

  /// All columns are on screen: the head of an empty one is as narrow as its
  /// strip ([kStrip]), a picture and no button.
  final bool strips;

  /// Filtered columns.
  final List<ColumnView> view;

  /// The shown column; null when all are.
  final String? active;

  /// Picks a column.
  final ValueChanged<String> onPick;

  @override
  Widget build(BuildContext context) => Row(
    children: [
      for (final v in view)
        if (strips && v.total == 0)
          _StripHead(v)
        else
          Expanded(
            child: Semantics(
              label: v.column.label,
              selected: v.column.id == active,
              excludeSemantics: true,
              child:
                  (v.column.id == active ? IconButton.filled : IconButton.new)(
                    key: ValueKey('col-${v.column.id}'),
                    isSelected: v.column.id == active,
                    tooltip: columnTooltip(v.column.id),
                    onPressed: () => onPick(v.column.id),
                    icon: Badge.count(
                      count: v.total,
                      isLabelVisible: v.total > 0,
                      // one-look: only the column that needs him has the alert
                      // dot; the other counts are no alerts and stay quiet
                      backgroundColor: v.column.id == 'needs_you'
                          ? null
                          : Theme.of(context)
                                .colorScheme
                                .surfaceContainerHighest,
                      textColor: v.column.id == 'needs_you'
                          ? null
                          : Theme.of(context).colorScheme.onSurface,
                      child: Icon(columnIcon(v.column.id)),
                    ),
                  ),
            ),
          ),
    ],
  );
}

/// The width of a column with no cards beside the others (`stillart.py` draws
/// the same strip).
const kStrip = 40.0;

/// The head of an empty column: its small icon over a 0.
class _StripHead extends StatelessWidget {
  const new(this.view);

  final ColumnView view;

  @override
  Widget build(BuildContext context) {
    final color = context.tone(Tone.muted);
    return Semantics(
      label: '${view.column.label}, 0',
      excludeSemantics: true,
      child: Tooltip(
        message: columnTooltip(view.column.id),
        child: SizedBox(
          key: ValueKey('strip-${view.column.id}'),
          width: kStrip,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(columnIcon(view.column.id), size: 16, color: color),
              Text(
                '0',
                style: TextStyle(color: color, fontSize: AppTextSize.caption),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

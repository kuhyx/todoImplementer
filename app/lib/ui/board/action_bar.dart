/// The buttons a card offers, exactly as the server lists them: enabled ones
/// run, disabled ones are drawn dimmed with a block badge, keep their
/// reason as screen-reader text (textgate) and show it in a tooltip on a
/// tap. `confirm` actions fire on a long
/// press only (hold-to-confirm instead of a "sure?" dialog).
library;

import 'package:design_system/design_system.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/ui/board/glyphs.dart';
import 'package:todo_implementer/ui/load_progress.dart';

/// Runs one action; the bar shows a spinner on it until the future ends.
typedef ActionTap = Future<void> Function(CardAction action);

/// Row of action buttons.
class ActionBar extends StatefulWidget {
  /// Creates the bar.
  const new({
    required this.actions,
    required this.onRun,
    this.onRefused,
    this.marked = const {},
    super.key,
  });

  /// What the server offers.
  final List<CardAction> actions;

  /// Ids with a dot: they answer what the card waits for.
  final Set<String> marked;

  /// Runs an enabled action.
  final ActionTap onRun;

  /// Told of a tap on a disabled one, after its reason shows: a refused Start
  /// goes to the input it waits for (kuhy, 2026-12-20).
  final void Function(CardAction action)? onRefused;

  @override
  State<ActionBar> createState() => _ActionBarState();
}

class _ActionBarState extends State<ActionBar> {
  String? _busy;
  LoadSteps _load = LoadSteps();

  Future<void> _run(CardAction a) async {
    setState(() {
      _busy = a.id;
      _load = LoadSteps();
    });
    try {
      await _load.run(() => widget.onRun(a));
    } finally {
      if (mounted) setState(() => _busy = null);
    }
  }

  @override
  Widget build(BuildContext context) => Wrap(
    spacing: AppSpacing.sm,
    runSpacing: AppSpacing.sm,
    children: [
      for (final a in widget.actions)
        _ActionButton(
          action: a,
          load: _busy == a.id ? _load : null,
          locked: _busy != null,
          onRun: () => _run(a),
          onRefused: widget.onRefused,
          marked: widget.marked.contains(a.id),
        ),
      if (_busy != null) LoadProgress(_load),
    ],
  );
}

/// One action whose button stands in a row with a field: the row has no room
/// for the wait's words, so they go on a line of their own above it.
class ActionLine extends StatefulWidget {
  /// Creates the row that [row] builds around the button of [action].
  const new({
    required this.action,
    required this.onRun,
    required this.row,
    super.key,
  });

  /// The server's action.
  final CardAction action;

  /// Runs it.
  final ActionTap onRun;

  /// The row, given the button and what a tap on it does (null while it may
  /// not run), for the keyboard's send.
  final Widget Function(Widget button, VoidCallback? run) row;

  @override
  State<ActionLine> createState() => _ActionLineState();
}

class _ActionLineState extends State<ActionLine> {
  LoadSteps? _load;

  Future<void> _run() async {
    final load = LoadSteps();
    setState(() => _load = load);
    try {
      await load.run(() => widget.onRun(widget.action));
    } finally {
      if (mounted) setState(() => _load = null);
    }
  }

  @override
  Widget build(BuildContext context) {
    final load = _load;
    final button = _ActionButton(
      action: widget.action,
      load: load,
      locked: load != null,
      onRun: _run,
    );
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        if (load != null) LoadProgress(load),
        KeyedSubtree(
          // keyed: the field keeps its focus as the line above comes and goes
          key: const ValueKey('action-row'),
          child: widget.row(
            button,
            widget.action.enabled && load == null ? _run : null,
          ),
        ),
      ],
    );
  }
}

class _ActionButton extends StatelessWidget {
  const new({
    required this.action,
    required this.load,
    required this.locked,
    required this.onRun,
    this.onRefused,
    this.marked = false,
  });

  final bool marked;
  final CardAction action;
  final LoadSteps? load;
  final bool locked;
  final VoidCallback onRun;
  final void Function(CardAction action)? onRefused;

  @override
  Widget build(BuildContext context) {
    final a = action;
    final live = a.enabled && !locked;
    final icon = switch (load) {
      final load? => LoadRing(load),
      null => Badge(isLabelVisible: marked, child: Icon(actionIcon(a.id))),
    };
    final button = IconButton(
      key: ValueKey('action-${a.id}'),
      // A disabled one's tooltip is its reason, shown on a tap (below).
      tooltip: a.enabled ? actionTooltip(a.id) : null,
      onPressed: live ? (a.confirm ? HapticFeedback.heavyImpact : onRun) : null,
      onLongPress: live && a.confirm ? onRun : null,
      icon: icon,
    );
    return Semantics(
      label: a.spoken,
      button: true,
      enabled: a.enabled,
      excludeSemantics: true,
      child: a.enabled
          ? button
          : tapTip(
              a.reason ?? actionTooltip(a.id),
              key: ValueKey('action-reason-${a.id}'),
              onTap: onRefused == null ? null : () => onRefused!(a),
              Badge(
                label: const Icon(Icons.block, size: AppSpacing.sm + 2),
                child: button,
              ),
            ),
    );
  }
}

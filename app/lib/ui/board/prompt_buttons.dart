/// Allow and Deny for the permission prompt a card's session waits at, in
/// words under the command (2ed6252f-0, 2026-12-24: "shows no way ofacutally
/// granitng them"; DOCS-term-asking.md).
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/ui/board/action_bar.dart';
import 'package:todo_implementer/ui/load_progress.dart';

/// The prompt [card] offers to answer, by its id; null without one.
String? promptOf(TaskCard card) =>
    card.actions.where((a) => a.id == 'allow').firstOrNull?.value;

/// The row; empty on a card with no prompt.
class PromptButtons extends StatefulWidget {
  /// Creates the row.
  const new({required this.card, required this.onRun, super.key});

  /// The card.
  final TaskCard card;

  /// Sends the answer; the button tapped spins until it is in.
  final ActionTap onRun;

  @override
  State<PromptButtons> createState() => _PromptButtonsState();
}

class _PromptButtonsState extends State<PromptButtons> {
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

  Widget _button(CardAction a) {
    final onPressed = _busy == null ? () => _run(a) : null;
    final key = Key('prompt-${a.id}');
    final child = _busy == a.id
        ? LoadMark(_load)
        : Text(a.id == 'allow' ? 'Allow' : 'Deny');
    return a.id == 'allow'
        ? FilledButton(key: key, onPressed: onPressed, child: child)
        : OutlinedButton(key: key, onPressed: onPressed, child: child);
  }

  @override
  Widget build(BuildContext context) {
    final offered = [
      for (final a in widget.card.actions)
        if (a.id == 'allow' || a.id == 'deny') a,
    ];
    if (offered.isEmpty) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(top: AppSpacing.sm),
      child: Wrap(
        spacing: AppSpacing.sm,
        runSpacing: AppSpacing.xs,
        children: [
          for (final a in offered) _button(a),
          if (_busy != null)
            LoadProgress(_load, spoken: _busy == 'allow' ? 'Allow' : 'Deny'),
        ],
      ),
    );
  }
}

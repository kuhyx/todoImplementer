/// The priority picker (action `priority`, T2583): one glyph chip per level,
/// the card's priority selected. Names live in tooltips and semantics only
/// (textgate). A tap sends {priority}; the PC sets it on every note behind
/// the card. As on the model chips, the tapped chip is selected at once and
/// goes back on a refusal ([PickHold]). A disabled picker keeps its reason
/// as screen-reader text.
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/ui/board/model_picker.dart';

/// Glyph of a priority level.
IconData priorityIcon(String level) => switch (level) {
  'high' => Icons.keyboard_double_arrow_up,
  'low' => Icons.keyboard_double_arrow_down,
  _ => Icons.drag_handle,
};

/// The picker of a card's `priority` offer, or nothing when it has none.
Widget? priorityRow(CardAction? offer, PickHold hold, ModelPick onPick) =>
    offer == null
    ? null
    : PriorityPicker(
        key: const ValueKey('pick-priority'),
        action: offer,
        hold: hold,
        onPick: onPick,
      );

/// Row of priority chips.
class PriorityPicker extends StatefulWidget {
  /// Creates the picker.
  const new({
    required this.action,
    required this.hold,
    required this.onPick,
    super.key,
  });

  /// The server's `priority` action: its levels, value and gate.
  final CardAction action;

  /// The taps so far, kept by the owner.
  final PickHold hold;

  /// Sends a pick; false when it was refused.
  final ModelPick onPick;

  @override
  State<PriorityPicker> createState() => _PriorityPickerState();
}

class _PriorityPickerState extends State<PriorityPicker> {
  Future<void> _pick(String level) async {
    final hold = widget.hold;
    late final int tap;
    setState(() => tap = hold.tap(level));
    final taken = await widget.onPick(level);
    hold.answer(tap, taken: taken);
    if (mounted) setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    final action = widget.action;
    final current = widget.hold.shown(action.value);
    return Semantics(
      label: action.spoken,
      container: true,
      child: Wrap(
        spacing: AppSpacing.xs,
        runSpacing: AppSpacing.xs,
        children: [
          for (final c in action.choices)
            Tooltip(
              message: c.label,
              child: ChoiceChip(
                key: ValueKey('priority-${c.id}'),
                avatar: Icon(priorityIcon(c.id), semanticLabel: c.label),
                label: const SizedBox.shrink(),
                labelPadding: EdgeInsets.zero,
                showCheckmark: false,
                selected: c.id == current,
                // The chosen chip stays enabled: a disabled one hides its own name.
                onSelected: action.enabled
                    ? (_) {
                        if (c.id != current) _pick(c.id);
                      }
                    : null,
              ),
            ),
        ],
      ),
    );
  }
}

/// The model picker (action `model`): one chip per server choice, the
/// model the card runs on selected. A model shows its short name (kuhy's own
/// pick, like a title); the default model carries the default glyph inline
/// (T2470). A tap pins it and the card's stage runs again
/// on it (modelswitch on the server). The tapped chip is selected at once,
/// back on a refusal: on a slow link the answer took seconds and the tap
/// looked dead (kuhy, 2026-12-24, 4789e9db-0); [PickHold] keeps it. A
/// disabled picker keeps its reason as screen-reader text (textgate). The
/// effort picker (action `effort`, b5c887e4-0) is the same row with the
/// `effort-` keys: the level his settings give the model carries the default
/// glyph.
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';

/// Sends the picked id; false when it was refused.
typedef ModelPick = Future<bool> Function(String id);

/// What one picker shows while the server's own value lags behind the taps:
/// the newest tap not refused, else the newest accepted one, else the
/// server's. An owner that can drop the picker (the sheet's closing panel)
/// holds this itself.
class PickHold {
  String? _server;

  /// The newest accepted pick and its tap number, until the server moves.
  String? _taken;
  int _takenAt = 0;
  int _taps = 0;

  /// The taps not answered yet, by tap number, oldest first.
  final _pending = <int, String>{};

  /// The id to select when the server says [server].
  String? shown(String? server) {
    if (server != _server) {
      _server = server;
      _taken = null;
    }
    return _pending.values.lastOrNull ?? _taken ?? server;
  }

  /// Records a tap on [id]; the number answers it.
  int tap(String id) {
    _pending[++_taps] = id;
    return _taps;
  }

  /// The answer to tap [n]: [taken] or refused. An accepted pick also
  /// outdates the taps before it.
  void answer(int n, {required bool taken}) {
    final id = _pending.remove(n);
    if (!taken || id == null || n < _takenAt) return;
    _taken = id;
    _takenAt = n;
    _pending.removeWhere((k, _) => k < n);
  }
}

/// Row of model chips.
class ModelPicker extends StatefulWidget {
  /// Creates the picker.
  const new({
    required this.action,
    required this.onPick,
    this.prefix = 'model',
    this.hold,
    super.key,
  });

  /// The server's `model` action: its choices, pin (`value`) and gate.
  final CardAction action;

  /// Sends a pick.
  final ModelPick onPick;

  /// The chips' key prefix: `model`, or `effort` for the effort row.
  final String prefix;

  /// The taps so far, when the owner keeps them; else the picker does.
  final PickHold? hold;

  @override
  State<ModelPicker> createState() => _ModelPickerState();
}

class _ModelPickerState extends State<ModelPicker> {
  late final PickHold _own = PickHold();

  PickHold get _hold => widget.hold ?? _own;

  Future<void> _pick(String id) async {
    final hold = _hold;
    late final int tap;
    setState(() => tap = hold.tap(id));
    final taken = await widget.onPick(id);
    hold.answer(tap, taken: taken);
    if (mounted) setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    final action = widget.action;
    final current = _hold.shown(action.value);
    return Semantics(
      label: action.spoken,
      container: true,
      child: Wrap(
        spacing: AppSpacing.xs,
        runSpacing: AppSpacing.xs,
        children: [
          for (final c in action.choices)
            ChoiceChip(
              key: ValueKey('${widget.prefix}-${c.id}'),
              label: c.isDefault
                  ? Row(
                      mainAxisSize: MainAxisSize.min,
                      spacing: AppSpacing.xs,
                      children: [
                        Text(c.label),
                        Icon(
                          Icons.auto_mode,
                          size: 16,
                          // A chip gives its label no icon colour.
                          color: c.id == current
                              ? Theme.of(context).colorScheme.onPrimary
                              : Theme.of(context).colorScheme.onSurface,
                          semanticLabel: 'default',
                        ),
                      ],
                    )
                  : Text(c.label),
              selected: c.id == current,
              // The chosen chip stays enabled: a disabled one hides its own name.
              onSelected: action.enabled
                  ? (_) {
                      if (c.id != current) _pick(c.id);
                    }
                  : null,
            ),
        ],
      ),
    );
  }
}

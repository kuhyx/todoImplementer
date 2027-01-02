/// The temporary default (4789e9db-0): one model and effort for every card,
/// automatic ones too, for the time he picks. The strip's button opens the
/// sheet: a row of models, a row of effort levels (the chip with the default
/// glyph leaves that half as usual and names what that is now: 21b9c44a-0),
/// how long, then the check. Glyphs and his own picks
/// only; the words are spoken and in the tooltips (textgate).
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/run_override.dart';

/// Sends a pick: `default` leaves a half as usual, null hours never end.
typedef OverridePick = void Function(String model, String effort, int? hours);

/// How long it can last, in hours; null: until he turns it off.
const List<int?> overrideHours = [1, 4, 24, 168, null];

/// The strip's button: in the accent colour while an override is on.
class OverrideButton extends StatelessWidget {
  /// Creates the button.
  const new({required this.value, required this.onPick, super.key});

  /// What is on now.
  final RunOverride value;

  /// Sends a pick.
  final OverridePick onPick;

  @override
  Widget build(BuildContext context) =>
      (value.isOn ? IconButton.filled : IconButton.new)(
        key: const Key('override'),
        tooltip: value.isOn ? 'changed' : 'model',
        isSelected: value.isOn,
        icon: const Icon(Icons.auto_mode),
        onPressed: () => showModalBottomSheet<void>(
          context: context,
          showDragHandle: true,
          isScrollControlled: true,
          builder: (_) => OverrideSheet(value: value, onPick: onPick),
        ),
      );
}

/// The three rows and the check.
class OverrideSheet extends StatefulWidget {
  /// Creates the sheet.
  const new({required this.value, required this.onPick, super.key});

  /// What is on now.
  final RunOverride value;

  /// Sends a pick; the sheet closes itself.
  final OverridePick onPick;

  @override
  State<OverrideSheet> createState() => _OverrideSheetState();
}

class _OverrideSheetState extends State<OverrideSheet> {
  late String _model = widget.value.model ?? usualChoice;
  late String _effort = widget.value.effort ?? usualChoice;
  late int? _hours = widget.value.isOn && widget.value.until == null ? null : 4;

  void _send(String model, String effort, int? hours) {
    Navigator.of(context).pop();
    widget.onPick(model, effort, hours);
  }

  @override
  Widget build(BuildContext context) {
    final on = widget.value;
    final usual = _model == usualChoice && _effort == usualChoice;
    return SafeArea(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(
          AppSpacing.md,
          0,
          AppSpacing.md,
          AppSpacing.md,
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          spacing: AppSpacing.md,
          children: [
            _Row(
              glyph: Icons.smart_toy_outlined,
              spoken: 'Model of every task',
              chips: _choices(
                'model',
                on.models,
                on.usualModel,
                _model,
                (id) => _model = id,
              ),
            ),
            _Row(
              glyph: Icons.speed,
              spoken: 'Effort of every task',
              chips: _choices(
                'effort',
                on.efforts,
                on.effortOn(_model), // a level belongs to its model
                _effort,
                (id) => _effort = id,
              ),
            ),
            _Row(
              glyph: Icons.timer_outlined,
              spoken: 'For how long',
              chips: [
                for (final h in overrideHours)
                  ChoiceChip(
                    key: ValueKey('override-hours-${h ?? 'none'}'),
                    tooltip: h == null ? 'forever' : _long(h),
                    label: h == null
                        ? const Icon(Icons.all_inclusive, size: 18)
                        : Text(h < 48 ? '$h h' : '${h ~/ 24} d'),
                    selected: h == _hours,
                    onSelected: (_) => setState(() => _hours = h),
                  ),
              ],
            ),
            Row(
              children: [
                if (on.isOn) ...[
                  IconButton(
                    key: const Key('override-off'),
                    tooltip: 'reset',
                    icon: const Icon(Icons.restart_alt),
                    onPressed: () => _send(usualChoice, usualChoice, null),
                  ),
                  if (on.until case final end?) ...[
                    const Icon(Icons.timer_off_outlined, semanticLabel: 'ends'),
                    const SizedBox(width: AppSpacing.xs),
                    Text(_clock(context, end), key: const Key('override-end')),
                  ] else
                    const Icon(
                      Icons.all_inclusive,
                      semanticLabel: 'until turned off',
                    ),
                ],
                const Spacer(),
                FilledButton(
                  key: const Key('override-apply'),
                  onPressed: usual && !on.isOn
                      ? null
                      : () => _send(_model, _effort, usual ? null : _hours),
                  child: const Icon(Icons.check, semanticLabel: 'Apply'),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  List<Widget> _choices(
    String half,
    List<OverrideChoice> all,
    String? usual,
    String picked,
    ValueChanged<String> pick,
  ) => [
    ChoiceChip(
      key: ValueKey('override-$half-$usualChoice'),
      tooltip: 'usual',
      label: Row(
        mainAxisSize: MainAxisSize.min,
        spacing: AppSpacing.xs,
        children: [
          if (usual != null) Text(usual),
          Icon(
            Icons.auto_mode,
            size: 18,
            color: _chipInk(context, on: picked == usualChoice),
          ),
        ],
      ),
      selected: picked == usualChoice,
      onSelected: (_) => setState(() => pick(usualChoice)),
    ),
    for (final c in all)
      ChoiceChip(
        key: ValueKey('override-$half-${c.id}'),
        label: Text(c.label),
        selected: picked == c.id,
        onSelected: (_) => setState(() => pick(c.id)),
      ),
  ];

  // A chip gives its label a text colour but no icon colour.
  static Color _chipInk(BuildContext context, {required bool on}) {
    final scheme = Theme.of(context).colorScheme;
    return on ? scheme.onPrimary : scheme.onSurface;
  }

  static String _long(int h) => h < 48 ? '$h hours' : '${h ~/ 24} days';

  /// The end as a clock time, with the date when it is not today.
  static String _clock(BuildContext context, int epoch) {
    final words = MaterialLocalizations.of(context);
    final end = DateTime.fromMillisecondsSinceEpoch(epoch * 1000);
    final time = words.formatTimeOfDay(
      TimeOfDay.fromDateTime(end),
      alwaysUse24HourFormat: true,
    );
    return DateUtils.isSameDay(end, DateTime.now())
        ? time
        : '${words.formatShortMonthDay(end)} $time';
  }
}

class _Row extends StatelessWidget {
  const new({required this.glyph, required this.spoken, required this.chips});

  final IconData glyph;
  final String spoken;
  final List<Widget> chips;

  @override
  Widget build(BuildContext context) => Row(
    spacing: AppSpacing.sm,
    children: [
      Icon(glyph, semanticLabel: spoken),
      Expanded(
        child: Wrap(
          spacing: AppSpacing.xs,
          runSpacing: AppSpacing.xs,
          children: chips,
        ),
      ),
    ],
  );
}

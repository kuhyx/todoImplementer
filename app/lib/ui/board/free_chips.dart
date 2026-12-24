/// The tokenless side of the strip over the board, where it is wide enough:
/// free quota left and free tokens used today (kuhy, 2026-11-20: "just how
/// many we still have left and how many we used"), and the no-limit runner's
/// last visit (DOCS-nolimit.md). Words show in the tooltips only (textgate).
library;

import 'dart:math';

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/model/usage/format.dart';
import 'package:todo_implementer/ui/board/glyphs.dart';
import 'package:todo_implementer/ui/shade.dart';

/// The width from which the chips fit beside the strip's glyphs.
const kChipsWidth = 260.0;

const Map<String, (IconData, Color, String)> _results = {
  'deployed': (
    Icons.rocket_launch_outlined,
    AppPalette.success,
    'gate green, fixes pushed and deployed',
  ),
  'green': (Icons.check, AppPalette.success, 'gate green, nothing pushed'),
  'pushed': (Icons.upload, AppPalette.success, 'gate green, fixes pushed'),
  'readonly': (
    Icons.visibility_outlined,
    AppPalette.success,
    'no gate, lint only',
  ),
  'red': (
    Icons.error_outline,
    AppPalette.danger,
    'a step failed, tickets filed',
  ),
  'slow': (
    Icons.hourglass_bottom,
    AppPalette.warning,
    'a step ran past 60 s, ticket filed',
  ),
  'stopped': (
    Icons.close,
    AppPalette.mutedOnDark,
    'stopped: a Claude route opened',
  ),
};

/// What the providers' free quotas still allow, summed; null when none told.
double? freeLeft(Json free) {
  final quotas = objs(free, 'quotas');
  if (quotas.isEmpty) return null;
  return quotas.fold<double>(
    0,
    (sum, q) => sum + max(0, numOf(q, 'total') - numOf(q, 'used')),
  );
}

/// The tokens our free workers used today; every client's when the gateway
/// does not split ours out.
double? freeUsed(Json free) {
  final tokens = objOr(free, 'tokens');
  if (tokens == null) return null;
  return tokens['ours'] is num
      ? numOf(tokens, 'ours')
      : numOf(tokens, 'in') + numOf(tokens, 'out');
}

/// The free-model and no-limit chips of [usage].
class FreeChips extends StatelessWidget {
  /// Creates the chips.
  const new({required this.usage, super.key});

  /// The `usage` node, once read.
  final Json? usage;

  Widget _chip(String key, IconData icon, String tip, {String? text}) => tapTip(
    tip,
    Row(
      key: Key(key),
      mainAxisSize: MainAxisSize.min,
      spacing: AppSpacing.xs,
      children: [
        Icon(icon, size: AppTextSize.body, semanticLabel: tip),
        if (text != null)
          Flexible(child: Text(text, overflow: TextOverflow.ellipsis)),
      ],
    ),
  );

  List<Widget> _free(Json free) {
    final state = str(free, 'state', 'unknown');
    return [
      _chip(
        'free-left',
        Icons.battery_charging_full,
        'Free quota left, summed over providers (gateway $state)',
        text: compact(freeLeft(free)),
      ),
      _chip(
        'free-used',
        Icons.toll_outlined,
        'Free tokens used today (gateway $state)',
        text: compact(freeUsed(free)),
      ),
    ];
  }

  Iterable<Widget> _noLimit(Json row) sync* {
    final active = flag(row, 'active');
    final repo = strOr(row, 'repo');
    if (!active && repo == null) return;
    yield _chip(
      'nolimit',
      active ? Icons.build : Icons.build_outlined,
      'No-limit runner: ${active ? 'on, no Claude route' : 'resting'}',
      text: repo,
    );
    if (_results[strOr(row, 'result')] case (
      final icon,
      final color,
      final t,
    )) {
      yield tapTip(
        t,
        Builder(
          builder: (context) => Icon(
            icon,
            size: AppTextSize.body,
            color: context.shade(color),
            semanticLabel: t,
          ),
        ),
        key: const Key('nolimit-result'),
      );
    }
  }

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) {
      final read = usage;
      if (read == null || box.maxWidth < kChipsWidth) {
        return const SizedBox.shrink();
      }
      return SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        child: Row(
          spacing: AppSpacing.md,
          children: [
            const SizedBox.shrink(),
            if (objOr(read, 'free') case final free?) ..._free(free),
            if (objOr(read, 'nolimit') case final row?) ..._noLimit(row),
          ],
        ),
      );
    },
  );
}

/// Opens the OmniRoute reconnect panel (T2636); amber while a free provider
/// is failing (an expired login).
class GatewayButton extends StatelessWidget {
  /// Creates the button.
  const new({required this.usage, required this.onTap, super.key});

  /// The `usage` node, once read.
  final Json? usage;

  /// Opens the panel.
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final free = objOr(usage ?? const {}, 'free') ?? const {};
    final failing = intOr(objOr(free, 'counts') ?? const {}, 'failing') ?? 0;
    return IconButton(
      key: const Key('gateway'),
      tooltip: failing > 0 ? 'gateway: $failing failing' : 'gateway',
      onPressed: onTap,
      icon: Icon(
        Icons.hub_outlined,
        color: failing > 0 ? AppPalette.warning : null,
      ),
    );
  }
}

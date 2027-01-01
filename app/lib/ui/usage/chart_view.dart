/// A chart block: title glyph, legend glyphs (2+ series), the plot, and a
/// tap readout of one label's values (the phone's hover layer).
library;

import 'package:design_system/design_system.dart';
import 'package:flutter/services.dart';
import 'package:todo_implementer/ui/usage/tiles_view.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/usage/format.dart';
import 'package:todo_implementer/ui/shade.dart';
import 'package:todo_implementer/ui/usage/blocks.dart';
import 'package:todo_implementer/ui/usage/chart_paint.dart';
import 'package:todo_implementer/ui/usage/glyphs.dart';

/// Height a chart takes on a page.
const chartHeight = 200.0;

/// Rows a ranking shows.
const rankRows = 6;

TextStyle _small(BuildContext context) =>
    TextStyle(fontSize: 11, color: context.tone(Tone.muted));

/// One chart.
class ChartView extends StatefulWidget {
  /// Creates the view.
  const new(this.block, {super.key});

  /// The chart.
  final ChartBlock block;

  @override
  State<ChartView> createState() => _ChartViewState();
}

class _ChartViewState extends State<ChartView> {
  int _selected = -1;

  ChartBlock get b => widget.block;

  Widget _header() {
    final i = _selected;
    return SizedBox(
      height: 24 * textGrowth(context),
      child: Row(
        children: [
          Icon(b.icon, size: 16, semanticLabel: b.semantics),
          if (b.series.length > 1)
            for (final s in b.series) ...[
              const SizedBox(width: AppSpacing.sm),
              Icon(
                s.icon,
                size: 14,
                color: seriesColor(s.color),
                semanticLabel: s.name,
              ),
            ],
          const Spacer(),
          if (i >= 0 && i < b.labels.length) ...[
            Text(b.labels[i], style: _small(context)),
            for (final s in b.series) ...[
              const SizedBox(width: AppSpacing.sm),
              Icon(Icons.circle, size: 8, color: seriesColor(s.color)),
              const SizedBox(width: 2),
              Text(
                i < s.values.length && s.values[i] != null
                    ? b.fmt(s.values[i]!)
                    : dash,
                style: const TextStyle(fontSize: 12),
              ),
            ],
          ],
        ],
      ),
    );
  }

  void _step(int by) {
    final count = b.labels.length;
    if (count == 0) return;
    setState(() => _selected = (_selected + by) % count);
  }

  @override
  Widget build(BuildContext context) => SizedBox(
    height: chartHeight * textGrowth(context),
    child: Column(
      children: [
        _header(),
        Expanded(
          child: b.kind == ChartKind.rank
              ? _Rank(b)
              : LayoutBuilder(
                  builder: (context, box) => _ByKey(
                    label: b.semantics,
                    onStep: _step,
                    child: GestureDetector(
                      behavior: HitTestBehavior.opaque,
                      excludeFromSemantics: true,
                      onTapDown: (d) => setState(
                        () => _selected = indexAt(
                          d.localPosition.dx,
                          box.maxWidth,
                          b.labels.length,
                        ),
                      ),
                      child: CustomPaint(
                        size: Size(box.maxWidth, box.maxHeight),
                        painter: ChartPainter(
                          b,
                          _selected,
                          Theme.of(context).colorScheme,
                        ),
                      ),
                    ),
                  ),
                ),
        ),
        if (b.kind != ChartKind.rank && b.labels.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(left: yGutter),
            child: SizedBox(
              width: double.infinity,
              child: Wrap(
                alignment: WrapAlignment.spaceBetween,
                spacing: AppSpacing.sm,
                children: [
                  Text(b.labels.first, style: _small(context)),
                  Text(b.labels.last, style: _small(context)),
                ],
              ),
            ),
          ),
      ],
    ),
  );
}

/// What a tap on the plot does, by keyboard: Enter or an arrow picks the next
/// or the previous point. The card shows its ring while the plot has the keys.
class _ByKey extends StatelessWidget {
  const new({required this.label, required this.onStep, required this.child});

  final String label;
  final ValueChanged<int> onStep;
  final Widget child;

  @override
  Widget build(BuildContext context) => MergeSemantics(
    child: Semantics(
      label: label,
      child: CallbackShortcuts(
        bindings: {
          const SingleActivator(LogicalKeyboardKey.arrowLeft): () => onStep(-1),
          const SingleActivator(LogicalKeyboardKey.arrowRight): () => onStep(1),
        },
        child: AppCard(
          padding: EdgeInsets.zero,
          onTap: () => onStep(1),
          child: child,
        ),
      ),
    ),
  );
}

/// A ranking: one bar per label (data), largest first, top [rankRows].
class _Rank extends StatelessWidget {
  const new(this.b);

  final ChartBlock b;

  @override
  Widget build(BuildContext context) {
    final s = b.series.first;
    final top = s.values.whereType<num>().fold<num>(0, (a, v) => v > a ? v : a);
    final n = b.labels.length < rankRows ? b.labels.length : rankRows;
    return Column(
      children: [
        for (var i = 0; i < n; i++)
          Expanded(
            child: Row(
              children: [
                AppDot(color: seriesColor(s.color)),
                const SizedBox(width: AppSpacing.xs),
                SizedBox(
                  width: 120,
                  child: Text(
                    b.labels[i],
                    style: _small(context),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
                Expanded(
                  child: LinearProgressIndicator(
                    value: top <= 0
                        ? 0
                        : ((s.values[i] ?? 0) / top).clamp(0, 1).toDouble(),
                  ),
                ),
                const SizedBox(width: AppSpacing.xs),
                Text(
                  s.values[i] == null ? dash : b.fmt(s.values[i]!),
                  style: const TextStyle(fontSize: 12),
                ),
              ],
            ),
          ),
      ],
    );
  }
}

/// How the weekly plan limit moved in this plan week, under its row in the
/// plan gauge's sheet (21b9c44a, kuhy 2026-12-24). The data is `week_history`
/// of `snap/usage`: a row holds until the next one, so an early reset is a
/// straight drop to zero. A fainter line is worked out from the token spend,
/// not read from the plan.
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';

const double _week = 7 * 86400.0;
const _gutter = 36.0;
const _head = 6.0;

/// The step line of one plan week; nothing when no change was recorded.
class UsageWeek extends StatelessWidget {
  /// Creates the graph.
  const new({
    required this.rows,
    required this.end,
    required this.now,
    super.key,
  });

  /// The changes, oldest first: `at`, `used` (0..1) and maybe `estimated`.
  final List<Json> rows;

  /// When the plan week ends, in epoch seconds.
  final double end;

  /// When the usage was read: the line stops there.
  final double now;

  @override
  Widget build(BuildContext context) => rows.isEmpty
      ? const SizedBox.shrink()
      : Padding(
          padding: const EdgeInsets.symmetric(horizontal: AppSpacing.md),
          child: Semantics(
            label: 'Weekly limit over this week',
            child: CustomPaint(
              key: const Key('usage-week'),
              size: const Size(double.infinity, 140),
              painter: _WeekPainter(rows, end, now),
            ),
          ),
        );
}

class _WeekPainter extends CustomPainter {
  const new(this.rows, this.end, this.now);

  final List<Json> rows;
  final double end;
  final double now;

  double get _start => end - _week;

  TextPainter _text(String text) => TextPainter(
    text: TextSpan(
      text: text,
      style: const TextStyle(color: AppPalette.mutedOnDark, fontSize: 10),
    ),
    textDirection: TextDirection.ltr,
  )..layout();

  static double _epoch(DateTime t) => t.millisecondsSinceEpoch / 1000;

  @override
  void paint(Canvas canvas, Size size) {
    final foot = size.height - AppSpacing.md;
    double x(double at) =>
        _gutter + (at - _start) / _week * (size.width - _gutter);
    double y(double used) => foot - used.clamp(0, 1) * (foot - _head);
    _grid(canvas, size, x, y);

    final read = Path();
    final guess = Path();
    final area = Path();
    var tip = Offset.zero;
    for (final (i, row) in rows.indexed) {
      final next = i + 1 < rows.length ? rows[i + 1] : null;
      final from = numOf(row, 'at');
      final to = next == null ? now.clamp(from, end) : numOf(next, 'at');
      final level = y(numOf(row, 'used'));
      tip = Offset(x(to), level);
      area.addRect(Rect.fromLTRB(x(from), level, tip.dx, foot));
      final line = flag(row, 'estimated') ? guess : read
        ..moveTo(x(from), level)
        ..lineTo(tip.dx, tip.dy);
      if (next != null) line.lineTo(tip.dx, y(numOf(next, 'used')));
    }
    final pen = Paint()
      ..color = AppPalette.accent
      ..strokeWidth = 2
      ..style = PaintingStyle.stroke;
    canvas
      ..drawPath(
        area,
        Paint()..color = AppPalette.accent.withValues(alpha: 0.12),
      )
      ..drawPath(read, pen)
      ..drawPath(
        guess,
        Paint.from(pen)..color = AppPalette.accent.withValues(alpha: 0.5),
      )
      ..drawCircle(tip, 3, Paint()..color = AppPalette.accent);
  }

  /// Lines at 0, 50 and 100 % and at each midnight, with the day's date.
  void _grid(
    Canvas canvas,
    Size size,
    double Function(double) x,
    double Function(double) y,
  ) {
    final thin = Paint()
      ..color = AppPalette.lineDark
      ..strokeWidth = 1;
    for (final part in const [0.0, 0.5, 1.0]) {
      final at = y(part);
      canvas.drawLine(Offset(_gutter, at), Offset(size.width, at), thin);
      final label = _text('${(part * 100).round()}%');
      label.paint(
        canvas,
        Offset(_gutter - 4 - label.width, at - label.height / 2),
      );
    }
    var from = _start;
    while (from < end) {
      final day = DateTime.fromMillisecondsSinceEpoch((from * 1000).round());
      final midnight = _epoch(DateTime(day.year, day.month, day.day + 1));
      final to = midnight < end ? midnight : end;
      final label = _text('${day.day}.${day.month}');
      if (x(to) - x(from) > label.width) {
        label.paint(
          canvas,
          Offset((x(from) + x(to) - label.width) / 2, y(0) + 3),
        );
      }
      if (midnight < end) {
        canvas.drawLine(Offset(x(to), y(1)), Offset(x(to), y(0)), thin);
      }
      from = to;
    }
  }

  @override
  bool shouldRepaint(_WeekPainter old) =>
      old.rows != rows || old.end != end || old.now != now;
}

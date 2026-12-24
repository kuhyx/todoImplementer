/// Draws the weekly plan limit over a span of time (`usage_week.dart`). The
/// dashed line is `week_forecast`: where the limit most likely goes until the
/// reset, in its likely range, with the time it is hit or else the share used
/// at the reset.
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';

const _gutter = 36.0;
const _head = 6.0;

/// Up to this many days each one has a line; a longer span has one a month.
const double _days = 8 * 86400.0;

/// The step line of the changes between two times.
class UsageWeekPainter extends CustomPainter {
  /// Creates the painter; times are in epoch seconds.
  const new({
    required this.rows,
    required this.start,
    required this.end,
    required this.now,
    required this.scheme,
    this.forecast,
  });

  /// The changes, oldest first: `at`, `used` (0..1) and maybe `estimated`.
  final List<Json> rows;

  /// The left edge.
  final double start;

  /// The right edge.
  final double end;

  /// Where the line stops, when it is before [end].
  final double now;

  /// Where it goes from [now] (`week_forecast`).
  final Json? forecast;

  /// The colours of the theme in use.
  final ColorScheme scheme;

  bool get _long => end - start > _days;

  TextPainter _text(String text) => TextPainter(
    text: TextSpan(
      text: text,
      style: TextStyle(color: scheme.onSurfaceVariant, fontSize: 10),
    ),
    textDirection: TextDirection.ltr,
  )..layout();

  static double _epoch(DateTime t) => t.millisecondsSinceEpoch / 1000;

  static DateTime _time(double at) =>
      DateTime.fromMillisecondsSinceEpoch((at * 1000).round());

  @override
  void paint(Canvas canvas, Size size) {
    final foot = size.height - AppSpacing.md;
    double x(double at) =>
        _gutter + (at - start) / (end - start) * (size.width - _gutter);
    double y(double used) => foot - used.clamp(0, 1) * (foot - _head);
    _grid(canvas, size, x, y);
    _ahead(canvas, x, y);
    if (rows.isEmpty) return;

    final read = Path();
    final guess = Path();
    final area = Path();
    final stop = now < end ? now : end;
    var tip = Offset.zero;
    for (final (i, row) in rows.indexed) {
      final next = i + 1 < rows.length ? rows[i + 1] : null;
      final from = numOf(row, 'at');
      final to = next == null ? (stop < from ? from : stop) : numOf(next, 'at');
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
      ..strokeWidth = _long ? 1 : 2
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
      );
    if (now < end) {
      canvas.drawCircle(tip, 3, Paint()..color = AppPalette.accent);
    }
  }

  /// The likely range, the dashed line up to the limit, and what it ends at.
  void _ahead(
    Canvas canvas,
    double Function(double) x,
    double Function(double) y,
  ) {
    final guess = forecast;
    final points = guess == null ? const <Json>[] : objs(guess, 'points');
    if (guess == null || points.length < 2) return;
    Offset spot(Json p, String key) =>
        Offset(x(numOf(p, 'at')), y(numOf(p, key)));
    canvas.drawPath(
      Path()..addPolygon([
        for (final p in points) spot(p, 'high'),
        for (final p in points.reversed) spot(p, 'low'),
      ], true),
      Paint()..color = scheme.onSurfaceVariant.withValues(alpha: 0.15),
    );
    final hit = guess['hits_at'] is num ? numOf(guess, 'hits_at') : null;
    final color = hit == null ? AppPalette.accent : AppPalette.danger;
    final last = hit == null ? spot(points.last, 'used') : Offset(x(hit), y(1));
    final line = Path()
      ..addPolygon([
        for (final p in points)
          if (hit == null || numOf(p, 'at') < hit) spot(p, 'used'),
        last,
      ], false);
    final pen = Paint()
      ..color = color
      ..strokeWidth = 2
      ..style = PaintingStyle.stroke;
    for (final part in line.computeMetrics()) {
      for (var from = 0.0; from < part.length; from += 7) {
        canvas.drawPath(part.extractPath(from, from + 4), pen);
      }
    }
    canvas.drawCircle(last, 3, Paint()..color = color);
    final label = _text(
      hit == null
          ? '${(numOf(points.last, 'used') * 100).round()}%'
          : _clock(hit),
    );
    label.paint(canvas, last + Offset(-label.width - 6, hit == null ? -14 : 4));
  }

  static String _clock(double at) {
    final t = _time(at);
    String two(int n) => n.toString().padLeft(2, '0');
    return '${t.day}.${t.month} ${two(t.hour)}:${two(t.minute)}';
  }

  /// Lines at 0, 50 and 100 % and at each midnight with the day's date, or at
  /// each month's start with its number.
  void _grid(
    Canvas canvas,
    Size size,
    double Function(double) x,
    double Function(double) y,
  ) {
    final thin = Paint()
      ..color = scheme.outline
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
    var from = start;
    while (from < end) {
      final t = _time(from);
      final cut = _epoch(
        _long
            ? DateTime(t.year, t.month + 1)
            : DateTime(t.year, t.month, t.day + 1),
      );
      final to = cut < end ? cut : end;
      final label = _text(_long ? '${t.month}' : '${t.day}.${t.month}');
      if (x(to) - x(from) > label.width) {
        label.paint(
          canvas,
          Offset((x(from) + x(to) - label.width) / 2, y(0) + 3),
        );
      }
      if (cut < end) {
        canvas.drawLine(Offset(x(to), y(1)), Offset(x(to), y(0)), thin);
      }
      from = to;
    }
  }

  @override
  bool shouldRepaint(UsageWeekPainter old) =>
      old.rows != rows ||
      old.start != start ||
      old.end != end ||
      old.now != now ||
      old.forecast != forecast ||
      old.scheme != scheme;
}

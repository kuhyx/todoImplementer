/// How the weekly plan limit moved, under its row in the plan gauge's sheet
/// (21b9c44a, kuhy 2026-12-24): this plan week with its forecast, each week
/// before it, or all of them at once ("ALL DATA historical ones"). A row holds
/// until the next one, so an early reset is a straight drop to zero. A fainter
/// line is worked out from the tokens spent, not read from the plan.
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/ui/board/usage_week_painter.dart';
import 'package:todo_implementer/ui/load_progress.dart';
import 'package:todo_implementer/ui/shade.dart';

const double _week = 7 * 86400.0;

/// Reads `GET /api/tokens/plan-weeks` from the PC.
typedef ReadPlanWeeks = Future<RelayOutcome> Function();

/// The rows (`at`, `used`, `estimated`) of a `plan-weeks` answer, which comes
/// in columns (contracts/plan-weeks.schema.json).
List<Json> planWeeks(Json data) {
  final percent = data['percent'] as List<Object?>;
  final estimated = data['estimated'] as List<Object?>;
  var at = 0;
  return [
    for (final (i, step) in (data['minutes'] as List<Object?>).indexed)
      {
        'at': (at += step! as int) * 60,
        'used': (percent[i]! as num) / 100,
        'estimated': estimated[i] == 1,
      },
  ];
}

/// The step line of one plan week; nothing when no change was recorded.
class UsageWeek extends StatefulWidget {
  /// Creates the graph.
  const new({
    required this.rows,
    required this.end,
    required this.now,
    this.forecast,
    this.older,
    super.key,
  });

  /// This week's changes, oldest first: `at`, `used` (0..1), `estimated`.
  final List<Json> rows;

  /// When the plan week ends, in epoch seconds.
  final double end;

  /// When the usage was read: the line stops there.
  final double now;

  /// Where it goes from [now] (`week_forecast`), if the server can tell.
  final Json? forecast;

  /// Reads the weeks before this one; null shows this week alone.
  final ReadPlanWeeks? older;

  @override
  State<UsageWeek> createState() => _UsageWeekState();
}

class _UsageWeekState extends State<UsageWeek> {
  List<Json>? _all;
  String? _error;

  /// Weeks before this one.
  int _back = 0;
  bool _whole = false;

  @override
  void initState() {
    super.initState();
    unawaited(_read());
  }

  LoadSteps _load = LoadSteps();

  Future<void> _read() async {
    final read = widget.older;
    if (read == null) return;
    _load = LoadSteps();
    final out = await _load.run(read);
    if (!mounted) return;
    setState(() {
      switch (out) {
        case RelayOk(:final data):
          _all = planWeeks(data);
        case RelayFailed(:final error):
          _error = error;
      }
    });
  }

  double get _first => numOf(_all!.first, 'at');

  /// How many weeks back the history reaches.
  int get _most => (_all?.isEmpty ?? true)
      ? 0
      : ((widget.end - _first) / _week).ceil().clamp(1, 9999) - 1;

  void _step(int by) => setState(() {
    _whole = false;
    _back = (_back + by).clamp(0, _most);
  });

  (double, double, List<Json>) get _shown {
    if (_whole) return (_first, widget.end, _all!);
    final end = widget.end - _back * _week;
    if (_back == 0) return (end - _week, end, widget.rows);
    return (
      end - _week,
      end,
      [
        for (final r in _all!)
          if (numOf(r, 'at') >= end - _week && numOf(r, 'at') < end) r,
      ],
    );
  }

  static String _day(double at) {
    final t = DateTime.fromMillisecondsSinceEpoch((at * 1000).round());
    String two(int n) => n.toString().padLeft(2, '0');
    return '${two(t.day)}.${two(t.month)}.${t.year}';
  }

  @override
  Widget build(BuildContext context) {
    if (widget.rows.isEmpty && widget.older == null) {
      return const SizedBox.shrink();
    }
    final (start, end, rows) = _shown;
    final live = _back == 0 || _whole;
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: AppSpacing.md),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          GestureDetector(
            onHorizontalDragEnd: _most == 0
                ? null
                : (d) => _step((d.primaryVelocity ?? 0) > 0 ? 1 : -1),
            child: Semantics(
              label: 'Weekly limit from ${_day(start)} to ${_day(end)}',
              child: CustomPaint(
                key: const Key('usage-week'),
                size: const Size(double.infinity, 140),
                painter: UsageWeekPainter(
                  rows: rows,
                  start: start,
                  end: end,
                  now: widget.now,
                  scheme: Theme.of(context).colorScheme,
                  forecast: live ? widget.forecast : null,
                ),
              ),
            ),
          ),
          if (widget.older != null) _controls(start, end),
        ],
      ),
    );
  }

  Widget _controls(double start, double end) => Row(
    mainAxisAlignment: MainAxisAlignment.center,
    children: [
      if (_error case final error?)
        IconButton(
          key: const Key('usage-week-retry'),
          tooltip: error,
          onPressed: () {
            setState(() => _error = null);
            unawaited(_read());
          },
          icon: const Icon(Icons.refresh, color: AppPalette.danger),
        )
      else if (_all == null)
        Flexible(
          child: LoadProgress(
            _load,
            key: const Key('usage-week-loading'),
            what: 'the older weeks',
          ),
        )
      else ...[
        IconButton(
          key: const Key('usage-week-before'),
          tooltip: 'Week before',
          onPressed: !_whole && _back < _most ? () => _step(1) : null,
          icon: const Icon(Icons.chevron_left),
        ),
        Flexible(
          child: FittedBox(
            fit: BoxFit.scaleDown,
            child: Text(
              '${_day(start)} – ${_day(end)}',
              style: TextStyle(color: context.shade(AppPalette.mutedOnDark)),
            ),
          ),
        ),
        IconButton(
          key: const Key('usage-week-after'),
          tooltip: 'Week after',
          onPressed: !_whole && _back > 0 ? () => _step(-1) : null,
          icon: const Icon(Icons.chevron_right),
        ),
        (_whole ? IconButton.filled : IconButton.new)(
          key: const Key('usage-week-whole'),
          tooltip: 'All weeks',
          isSelected: _whole,
          onPressed: _most == 0 ? null : () => setState(() => _whole = !_whole),
          icon: const Icon(Icons.zoom_out_map),
          selectedIcon: const Icon(Icons.zoom_in_map),
        ),
      ],
    ],
  );
}

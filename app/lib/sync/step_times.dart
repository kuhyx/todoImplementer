/// How long each step of a wait took of late, kept on the device: so that a
/// slow one is seen while it runs, and found later (kuhy, 2026-12-29:
/// 7fedabfb-4).
library;

import 'dart:async';
import 'dart:math';

import 'package:shared_preferences/shared_preferences.dart';
import 'package:todo_implementer/sync/load_steps.dart';

/// The kept lengths.
class StepTimes {
  /// Creates the log over [_prefs].
  new(this._prefs);

  /// The app's own; null before its start and in the PC page's demo.
  static StepTimes? here;

  /// How many lengths of a step are kept.
  static const kept = 20;

  /// A step is never slow before this.
  static const leastSlow = Duration(seconds: 5);

  final SharedPreferences _prefs;

  static String _key(LoadStep step) => 'todoimpl.step_ms.${step.name}';

  /// The last lengths of [step], the last one at the end.
  List<Duration> of(LoadStep step) => [
    for (final ms in _prefs.getStringList(_key(step)) ?? const <String>[])
      Duration(milliseconds: int.tryParse(ms) ?? 0),
  ];

  /// Keeps that [step] took [length].
  void add(LoadStep step, Duration length) {
    final all = [...of(step), length];
    unawaited(
      _prefs.setStringList(_key(step), [
        for (final d in all.skip(max(0, all.length - kept)))
          '${d.inMilliseconds}',
      ]),
    );
  }

  /// The middle one of the last lengths; null before the first.
  Duration? usual(LoadStep step) {
    final all = of(step)..sort();
    return all.isEmpty ? null : all[all.length ~/ 2];
  }

  /// Whether [step] runs much longer than usual after [length].
  bool isSlow(LoadStep step, Duration length) {
    final least = (usual(step) ?? Duration.zero) * 3;
    return length > (least > leastSlow ? least : leastSlow);
  }
}

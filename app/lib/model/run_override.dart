/// The board's `run_override` (`contracts/board.schema.json`): kuhy's
/// temporary default model and effort for every card without a pick of its
/// own, automatic ones too (4789e9db-0).
library;

import 'package:flutter/foundation.dart';
import 'package:todo_implementer/model/json.dart';

/// The id that leaves a half as usual.
const usualChoice = 'default';

/// One model or effort level he can pick.
typedef OverrideChoice = ({String id, String label});

/// What is on now, and what he can pick.
@immutable
class RunOverride {
  /// Creates it.
  const new({
    required this.models,
    required this.efforts,
    this.model,
    this.effort,
    this.until,
  });

  /// Parses the board's `run_override`.
  factory fromJson(Json j) => RunOverride(
    model: strOr(j, 'model'),
    effort: strOr(j, 'effort'),
    until: intOr(j, 'until'),
    models: _choices(j, 'models'),
    efforts: _choices(j, 'efforts'),
  );

  static List<OverrideChoice> _choices(Json j, String key) => [
    for (final c in objs(j, key)) (id: str(c, 'id'), label: str(c, 'label')),
  ];

  /// The model every card runs on; null: each card's usual one.
  final String? model;

  /// The effort level every card runs on; null: the usual one.
  final String? effort;

  /// When it ends by itself (epoch s); null: when he turns it off.
  final int? until;

  /// The models he can pick.
  final List<OverrideChoice> models;

  /// The effort levels he can pick.
  final List<OverrideChoice> efforts;

  /// Whether it changes anything now.
  bool get isOn => model != null || effort != null;
}

/// The board's `run_override` (`contracts/board.schema.json`): kuhy's
/// temporary default model and effort for every card without a pick of its
/// own, automatic ones too (4789e9db-0).
library;

import 'package:flutter/foundation.dart';
import 'package:todo_implementer/model/json.dart';

/// The id that leaves a half as usual.
const usualChoice = 'default';

/// One model or effort level he can pick; [effort] is the level his settings
/// give that model.
typedef OverrideChoice = ({String id, String label, String? effort});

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
    this.usualModel,
    this.usualEffort,
  });

  /// Parses the board's `run_override`.
  factory fromJson(Json j) => RunOverride(
    model: strOr(j, 'model'),
    effort: strOr(j, 'effort'),
    until: intOr(j, 'until'),
    usualModel: strOr(objOr(j, 'usual') ?? const {}, 'model'),
    usualEffort: strOr(objOr(j, 'usual') ?? const {}, 'effort'),
    models: _choices(j, 'models'),
    efforts: _choices(j, 'efforts'),
  );

  static List<OverrideChoice> _choices(Json j, String key) => [
    for (final c in objs(j, key))
      (id: str(c, 'id'), label: str(c, 'label'), effort: strOr(c, 'effort')),
  ];

  /// The model every card runs on; null: each card's usual one.
  final String? model;

  /// The effort level every card runs on; null: the usual one.
  final String? effort;

  /// When it ends by itself (epoch s); null: when he turns it off.
  final int? until;

  /// The name of the model his settings give a card; null when unknown.
  final String? usualModel;

  /// The level his settings give [usualModel]; null when unknown.
  final String? usualEffort;

  /// The usual level of a card on [model] ([usualChoice]: on the usual one).
  String? effortOn(String model) => model == usualChoice
      ? usualEffort
      : models.where((m) => m.id == model).firstOrNull?.effort;

  /// The models he can pick.
  final List<OverrideChoice> models;

  /// The effort levels he can pick.
  final List<OverrideChoice> efforts;

  /// Whether it changes anything now.
  bool get isOn => model != null || effort != null;
}

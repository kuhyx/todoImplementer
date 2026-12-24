/// The model, effort and priority picks of a card's sheet: a tap shows at
/// once ([PickHold]) and the sheet stays open, so he can pick another one and
/// press Start.
library;

import 'package:flutter/widgets.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/board/model_picker.dart';
import 'package:todo_implementer/ui/board/priority_picker.dart';

/// How long a pick may stay unanswered: then its chip goes back to what the
/// PC last said and the sheet draws the refusal. With no limit, a pick to a
/// PC that is off kept the chip selected with no sign (4789e9db-0).
const kPickPatience = Duration(seconds: 15);

/// One sheet's picks. The sheet keeps it for as long as it is open.
class CardPicks {
  /// Creates the picks of one sheet.
  new({
    required this.send,
    required this.onError,
    required this.draw,
    required this.onPriority,
  });

  /// Sends a relay call of the card.
  final Future<RelayOutcome> Function(
    String kind,
    Json args, {
    Duration? timeout,
  })
  send;

  /// Told of every refusal.
  final ValueChanged<RelayFailed> onError;

  /// Draws a refusal's glyph; null clears it.
  final ValueChanged<RelayFailed?> draw;

  /// Reads the card again after a priority pick: whether Start asks first
  /// (`waits`) follows the priority.
  final VoidCallback onPriority;

  final _model = PickHold();
  final _effort = PickHold();
  final _priority = PickHold();

  /// The newest pick's number: an older pick's late refusal draws nothing.
  int _newest = 0;

  Future<bool> _pick(String kind, Json args) async {
    draw(null);
    final pick = ++_newest;
    final out = await send(kind, args, timeout: kPickPatience);
    if (out is! RelayFailed) return true;
    onError(out);
    if (pick == _newest) draw(out);
    return false;
  }

  Future<bool> _pickPriority(String level) async {
    final taken = await _pick('task_priority', {'priority': level});
    if (taken) onPriority();
    return taken;
  }

  /// The model and effort chips: [model] and [effort] pickers when offered.
  List<Widget> chips(CardAction? model, CardAction? effort) => [
    if (model != null)
      ModelPicker(
        key: const ValueKey('pick-model'),
        action: model,
        hold: _model,
        onPick: (id) => _pick('task_model', {'model': id}),
      ),
    if (effort != null)
      ModelPicker(
        key: const ValueKey('pick-effort'),
        action: effort,
        prefix: 'effort',
        hold: _effort,
        onPick: (id) => _pick('task_effort', {'effort': id}),
      ),
  ];

  /// [chips] as one line each that slides sideways, for a slim sheet.
  List<Widget> lines(CardAction? model, CardAction? effort) => [
    for (final (i, pick) in chips(model, effort).indexed)
      SingleChildScrollView(
        key: ValueKey('sheet-pickers-$i'),
        scrollDirection: Axis.horizontal,
        child: pick,
      ),
  ];

  /// The priority chips when [offer]ed.
  Widget? priority(CardAction? offer) =>
      priorityRow(offer, _priority, _pickPriority);
}

/// What came of a send of the new task form, in words: which card each task
/// is on and whether Claude has it (DOCS-native-app.md, "The app tells you
/// where a task went").
library;

import 'package:flutter/foundation.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/json.dart';

/// What the PC answered to the tasks of one send.
@immutable
class SentTasks {
  /// Reads [answers], the 200 bodies of `new_task`; [manual] is a task for
  /// kuhy himself, [skipped] the picked repos that no longer exist.
  new(List<Json> answers, {this.manual = false, this.skipped = const []})
    : _answers = answers,
      cards = [for (final a in answers) ?_card(a)];

  final List<Json> _answers;

  /// Whether the work is kuhy's own (no session gets it).
  final bool manual;

  /// Picked repos that no longer exist: the task went to the others only.
  final List<String> skipped;

  /// The cards they are on; none while offline or before the repo is known.
  final List<TaskCard> cards;

  static TaskCard? _card(Json answer) => switch (objOr(answer, 'task')) {
    final task? => TaskCard.fromJson(task),
    null => null,
  };

  /// The words for him.
  String get words => [
    _went,
    if (skipped.isNotEmpty)
      'Skipped ${skipped.map((r) => r.split('/').last).join(', ')}: '
          'no longer on GitHub.',
  ].join(' ');

  String get _went {
    if (_answers.any((a) => flag(a, 'queued'))) {
      return 'Kept on the phone. It goes out once the PC is reachable.';
    }
    if (cards.isEmpty) return 'Sent. Claude finds the repo for it.';
    final where = cards.length == 1
        ? "${cards.single.repo?.split('/').last ?? cards.single.title}'s card"
        : '${cards.length} cards';
    if (manual) return 'On $where, for you to do.';
    return _answers.every((a) => flag(a, 'started'))
        ? 'Sent to Claude, on $where.'
        : 'On $where. Claude gets it as soon as it can.';
  }
}

/// What only kuhy can do, given to his Tasks app (kuhyx/universal-todo-lock):
/// every open `MANUAL WORK REQUIRED:` part and card. A tap there opens the
/// card here (DOCS-native-app.md, "The `Tasks` app shows your own work").
library;

import 'dart:async';

import 'package:calendar_handoff/calendar_handoff.dart';
import 'package:flutter/foundation.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/ui/board/new_task_text.dart';

/// The open manual work of [board] by its id: a part's own, or the card's
/// when it has no parts.
Map<String, HandedTask> manualWork(Board board) => {
  for (final card in board.tasks)
    if (card.column != 'done') ...{
      for (final part in card.parts)
        if (part.state == 'human')
          part.id: _task(part.title, card, part.yourSteps),
      if (card.parts.isEmpty && card.title.startsWith(kManualTitle))
        card.id: _task(card.title, card, card.yourSteps),
    },
};

HandedTask _task(String title, TaskCard card, String? steps) => HandedTask(
  title: title.startsWith(kManualTitle)
      ? title.substring(kManualTitle.length).trim()
      : title,
  notes: [?card.repo, ...card.repos, ?steps].join('\n'),
);

/// Gives the Tasks app each new list, and fires when he taps one of its tasks.
class GivenTasks extends ChangeNotifier {
  /// Creates the link; tests replace [give] and [listen].
  new({this.give = giveTasks, this.listen = listenForTodo});

  /// Hands the whole list over.
  final Future<void> Function(Map<String, HandedTask> tasks) give;

  /// Calls back with the id of a task he tapped in Tasks.
  final Future<void> Function(void Function(String id) open) listen;

  /// The task he tapped last.
  String? tapped;

  String? _last;

  /// Listens for taps, also for the one that started the app.
  Future<void> start() => listen((id) {
    tapped = id;
    notifyListeners();
  });

  /// Gives the list of [board] when it is not the one given last: a board
  /// comes many times a minute.
  Future<void> from(Board board) async {
    final work = manualWork(board);
    final list = [
      for (final MapEntry(:key, :value) in work.entries)
        '$key\n${value.title}\n${value.notes}',
    ].join('\n\n');
    if (list == _last) return;
    _last = list;
    try {
      await give(work);
    } on Object catch (e) {
      _last = null; // the next board tries again
      debugPrint('TodoImpl: no list for Tasks: $e');
    }
  }
}

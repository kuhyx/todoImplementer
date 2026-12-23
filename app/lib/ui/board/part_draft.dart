/// The draft of one repo part's editor (kuhy, 2026-12-23: "the prompt should
/// stay drafted even when everything fails"): a refused save, a closed card
/// or a reload keeps the title and the text being written. Only an accepted
/// save or the editor's own cancel drops it.
library;

import 'dart:async';
import 'dart:convert';

import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/ui/board/new_task_draft.dart';

/// A part's title and text.
typedef PartText = ({String title, String body});

/// What the editor held ([now]) and the part's own text it began from.
typedef PartDraft = ({PartText now, PartText from});

NewTaskDrafts _store(String card, String part) =>
    messageDrafts('part.$card.$part');

/// The draft of [part] on [card], or null when there is none.
Future<PartDraft?> loadPartDraft(String card, String part) async {
  final kept = await _store(card, part).load();
  if (kept == null) return null;
  try {
    final raw = jsonDecode(kept.text) as Json;
    PartText text(String key) {
      final t = raw[key] as Json;
      return (title: t['title'] as String, body: t['body'] as String);
    }

    return (now: text('now'), from: text('from'));
  } on Object {
    return null; // a damaged one is no draft
  }
}

/// Keeps [draft]; one that changes nothing is no draft.
Future<void> keepPartDraft(String card, String part, PartDraft draft) {
  final (:now, :from) = draft;
  if (now == from) return dropPartDraft(card, part);
  Json json(PartText t) => {'title': t.title, 'body': t.body};
  return _store(card, part).saveState(
    NewTaskDraft(
      text: jsonEncode({'now': json(now), 'from': json(from)}),
      picked: const [],
    ),
  );
}

/// No draft of [part] any more.
Future<void> dropPartDraft(String card, String part) =>
    _store(card, part).clear();

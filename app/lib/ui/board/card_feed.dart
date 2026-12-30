/// What fills a card's sheet: its session's transcript, or the note (and its
/// images) while there is no session.
library;

import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/detail.dart';
import 'package:todo_implementer/site/site_relay.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/sessions_feed.dart';
import 'package:todo_implementer/ui/board/note_images.dart';
import 'package:todo_implementer/ui/load_progress.dart';
import 'package:todo_implementer/ui/sessions/transcript_view.dart';

/// The middle of the sheet.
class CardFeed extends StatelessWidget {
  /// Creates it.
  const new({
    required this.card,
    required this.detail,
    required this.wait,
    required this.feed,
    required this.relay,
    required this.all,
    required this.failed,
    required this.onChanged,
    super.key,
  });

  /// The card.
  final TaskCard card;

  /// Its detail, once read.
  final TaskDetail? detail;

  /// Its session's transcript, once it has one.
  final TranscriptFeed? feed;

  /// Where images come from; the site's demo draws its own steps.
  final BoardRelay relay;

  /// Shows every row of the transcript, not only Claude's words.
  final bool all;

  /// The wait for the detail, and for the transcript after it.
  final LoadSteps wait;

  /// The detail did not come: nothing to wait for.
  final bool failed;

  /// Reads the card again (the demo's next step).
  final Future<void> Function() onChanged;

  @override
  Widget build(BuildContext context) {
    if (relay case final SiteRelay s) {
      return SiteStepView(relay: s, id: card.id, onChanged: onChanged);
    }
    if (feed case final feed?) return TranscriptView(feed: feed, all: all);
    final detail = this.detail;
    if (detail == null) {
      return failed
          ? const SizedBox.shrink()
          : Center(child: LoadProgress(wait, spoken: 'the card'));
    }
    return SingleChildScrollView(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          NoteImages(images: card.images, relay: relay),
          SelectableText(
            detail.body.isEmpty ? card.current : detail.body,
            key: const Key('sheet-note'),
          ),
        ],
      ),
    );
  }
}

/// One glyph per server id: the board paints icons, never the server's
/// labels (textgate). Labels and reasons stay as screen-reader text.
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board_view.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/shade.dart';

/// Marks what the Activity app (personal-activity-tracker) suggested: a card,
/// a part, the filter that shows only those.
class SuggestedMark extends StatelessWidget {
  /// Creates the mark.
  const new({super.key});

  /// What it says to a screen reader and in its tooltip.
  static const word = 'suggested';

  @override
  Widget build(BuildContext context) => Tooltip(
    message: word,
    child: Icon(
      Icons.lightbulb_outline,
      size: AppTextSize.body,
      color: context.tone(Tone.accent),
    ),
  );
}

/// Glyph of a card action id.
IconData actionIcon(String id) => switch (id) {
  'start' => Icons.play_arrow,
  'spec-answers' => Icons.question_answer_outlined,
  'spec-ok' => Icons.thumb_up_alt_outlined,
  'send' => Icons.send,
  'ship' => Icons.rocket_launch_outlined,
  'cancel' => Icons.stop_circle_outlined,
  'lesson-approve' => Icons.school_outlined,
  'copy-resume' => Icons.content_copy,
  'open' => Icons.terminal,
  'open-file' => Icons.file_open_outlined,
  'open-folder' => Icons.folder_open_outlined,
  'go' => Icons.bolt,
  'copy-fix' => Icons.build_outlined,
  'rerun' => Icons.replay,
  'allow' => Icons.check,
  'deny' => Icons.close,
  'wont' => Icons.do_not_disturb_on_outlined,
  'done-manually' => Icons.done_all,
  'done-when' => Icons.flag_outlined,
  'model' => Icons.psychology_outlined,
  'merge' => Icons.merge,
  'dismiss' => Icons.close,
  _ => Icons.help_outline,
};

/// Glyph of a column id.
IconData columnIcon(String id) => switch (id) {
  'backlog' => Icons.inbox_outlined,
  'running' => Icons.autorenew,
  'needs_you' => Icons.front_hand_outlined,
  'finished' => Icons.flag_outlined,
  'done' => Icons.check_circle_outline,
  _ => Icons.view_column_outlined,
};

/// One-word tooltip for each column icon.
String columnTooltip(String id) => switch (id) {
  'backlog' => 'backlog',
  'running' => 'running',
  'needs_you' => 'needs',
  'finished' => 'finished',
  'done' => 'done',
  _ => 'column',
};

/// One-word tooltip for each action icon.
String actionTooltip(String id) => switch (id) {
  'start' => 'start',
  'spec-answers' => 'spec',
  'spec-ok' => 'ok',
  'send' => 'send',
  'ship' => 'ship',
  'cancel' => 'cancel',
  'lesson-approve' => 'lesson',
  'copy-resume' => 'copy',
  'open' => 'open',
  'open-file' => 'file',
  'open-folder' => 'folder',
  'go' => 'go',
  'copy-fix' => 'fix',
  'rerun' => 'rerun',
  'allow' => 'allow',
  'deny' => 'deny',
  'wont' => 'wont',
  'done-manually' => 'manual',
  'done-when' => 'goal',
  'model' => 'model',
  'merge' => 'merge',
  'dismiss' => 'dismiss',
  _ => 'action',
};

/// Glyph of a sort order.
IconData sortIcon(BoardSort s) => switch (s) {
  BoardSort.effort => Icons.low_priority,
  BoardSort.priority => Icons.flag_outlined,
  BoardSort.updated => Icons.schedule,
  BoardSort.cost => Icons.attach_money,
  BoardSort.title => Icons.sort_by_alpha,
};

/// A sort order in one word.
String sortWord(BoardSort s) => switch (s) {
  BoardSort.effort => 'Effort',
  BoardSort.priority => 'Priority',
  BoardSort.updated => 'Updated',
  BoardSort.cost => 'Cost',
  BoardSort.title => 'Title',
};

/// Glyph of a Needs-you category.
IconData needsIcon(String category) => switch (category) {
  'questions' => Icons.question_mark,
  'criteria' => Icons.checklist,
  'action' => Icons.touch_app_outlined,
  'auto' => Icons.healing_outlined,
  'phone' => Icons.smartphone,
  'permission' => Icons.lock_open_outlined,
  _ => Icons.front_hand_outlined,
};

/// Glyph of a relay error code (DOCS-native-app-relay.md, "Results").
IconData codeIcon(String code) => switch (code) {
  'disabled' => Icons.block,
  'offline' || 'upstream_unavailable' => Icons.cloud_off,
  'rate_limited' => Icons.speed,
  'expired' || 'gave_up' || 'timeout' => Icons.timer_off_outlined,
  'unsealed' || 'forbidden' => Icons.lock_outline,
  'not_found' => Icons.search_off,
  'conflict' => Icons.sync_problem,
  'cancelled' => Icons.cancel_outlined,
  _ => Icons.error_outline,
};

/// [child] whose [message] (a server reason or error text) shows in a
/// tooltip on a tap, not only on a long press. The message stays out of the
/// semantics tree: [child] carries it already.
Widget tapTip(String message, Widget child, {Key? key, VoidCallback? onTap}) =>
    Tooltip(
      key: key,
      message: message,
      triggerMode: TooltipTriggerMode.tap,
      onTriggered: onTap,
      excludeFromSemantics: true,
      showDuration: const Duration(seconds: 8),
      child: child,
    );

/// A refusal's code glyph in red; a tap shows the server's error text.
Widget failureGlyph(RelayFailed f, {required Key key}) => tapTip(
  f.error,
  Builder(
    builder: (context) => Icon(
      codeIcon(f.code),
      key: key,
      // null: he gave it up himself, which is no error
      color: context.maybeTone(f.code == 'cancelled' ? null : Tone.danger),
      semanticLabel: f.error,
    ),
  ),
);

/// The server's error text of a refusal, in words on the page: a lone glyph
/// did not say what is wrong (kuhy, 2026-12-23: "no error message no what is
/// wrong"). Screen readers get it from the glyph, which always stands by.
Widget failureWords(RelayFailed f) => ExcludeSemantics(
  child: Builder(
    builder: (context) => SelectableText(
      f.error,
      style: TextStyle(
        fontSize: AppTextSize.caption,
        color: context.tone(Tone.danger),
      ),
    ),
  ),
);

/// A refusal's glyph with its words beside it; [key] is the glyph's.
Widget failureNote(RelayFailed f, {required Key key}) => Padding(
  padding: const EdgeInsets.all(AppSpacing.sm),
  child: Row(
    mainAxisSize: MainAxisSize.min,
    spacing: AppSpacing.sm,
    children: [
      failureGlyph(f, key: key),
      Flexible(child: failureWords(f)),
    ],
  ),
);

/// The colour a status is drawn in.
Tone statusColor(String status) => switch (status) {
  'needs_you' || 'waiting_phone_update' => Tone.warning,
  'working' || 'shipping' || 'queued' => Tone.accent,
  'paused_limit' => Tone.danger,
  'finished' => Tone.success,
  _ => Tone.muted,
};

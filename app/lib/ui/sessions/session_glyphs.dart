/// Glyphs and tones of the sessions page (web `sessions/labels.ts`). The
/// words live only in semantics labels: the page shows icons and numbers
/// (textgate).
library;

import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/sessions.dart';
import 'package:todo_implementer/model/sessions_view.dart';
import 'package:todo_implementer/sync/sessions_feed.dart';
import 'package:todo_implementer/ui/shade.dart';
import 'package:todo_implementer/ui/board/glyphs.dart' show tapTip;

export 'session_spoken.dart';

/// Glyph of a status tag.
IconData statusIcon(SessionStatus s) => switch (s) {
  SessionStatus.needsAction => Icons.priority_high,
  SessionStatus.question => Icons.question_mark,
  SessionStatus.untagged => Icons.label_off_outlined,
  SessionStatus.running => Icons.autorenew,
  SessionStatus.done => Icons.check_circle_outline,
  SessionStatus.continuing => Icons.redo,
  SessionStatus.abandoned => Icons.block,
};

/// Tone: what wants kuhy is danger, unknown is warning, live work is info,
/// finished is muted.
Tone statusTone(SessionStatus s) => switch (s) {
  SessionStatus.needsAction || SessionStatus.question => Tone.danger,
  SessionStatus.untagged => Tone.warning,
  SessionStatus.running => Tone.info,
  SessionStatus.done ||
  SessionStatus.continuing ||
  SessionStatus.abandoned => Tone.muted,
};

/// The continue glyph: a `cont-auto-<id>` session continues another.
const IconData kContinueIcon = Icons.subdirectory_arrow_right;

/// Glyph of a mark (null: the "all marks" filter).
IconData markIcon(SessionMark? m) => switch (m) {
  SessionMark.manual => Icons.person_outline,
  SessionMark.tag => Icons.sell_outlined,
  SessionMark.open => Icons.radio_button_unchecked,
  null => Icons.select_all,
};

final RegExp _familyId = RegExp(
  r'^claude-(fable|haiku|opus|sonnet)-(\d+)(?:-(\d{1,2}))?(?:-\d{8})?$',
);

/// Short name of a model id as the server's `modelpick.label_of` makes it
/// (`claude-opus-5-6` is `Opus 5.6`, any newer family id too), else the id.
String modelLabel(String id) {
  final m = _familyId.firstMatch(id);
  if (m == null) return id;
  final family = m.group(1)!;
  final minor = m.group(3);
  return '${family[0].toUpperCase()}${family.substring(1)} '
      '${m.group(2)}${minor == null ? '' : '.$minor'}';
}

/// One-word tooltip for each session button.
String sessionTooltip(String id) => switch (id) {
  'resume' => 'terminal',
  'copy' => 'copy',
  'handoff' => 'board',
  'copy-all' => 'copy',
  'mark' => 'done',
  'unmark' => 'undo',
  'delete' => 'delete',
  'stop' => 'stop',
  'send' => 'send',
  _ => id,
};

/// Glyph of a sort key.
IconData sortIcon(SessionSort s) => switch (s) {
  SessionSort.group => Icons.circle_outlined,
  SessionSort.age => Icons.schedule,
  SessionSort.project => Icons.folder_outlined,
  SessionSort.title => Icons.sort_by_alpha,
  SessionSort.mark => Icons.check,
};

/// A sort key in one word.
String sortWord(SessionSort s) => switch (s) {
  SessionSort.group => 'Status',
  SessionSort.age => 'Age',
  SessionSort.project => 'Project',
  SessionSort.title => 'Title',
  SessionSort.mark => 'Done',
};

/// Glyph of an answer.
IconData outcomeIcon(OutcomeKind k) => switch (k) {
  OutcomeKind.ok => Icons.check,
  OutcomeKind.refused => Icons.lock_outline,
  OutcomeKind.queued => Icons.cloud_upload_outlined,
  OutcomeKind.failed => Icons.error_outline,
};

/// The answer as a glyph; its own words are the semantics label, and a
/// tap shows them in a tooltip.
Widget outcomeGlyph(SessionOutcome o, {Key? key}) {
  final words = o.summary.isEmpty ? o.kind.name : o.summary;
  return tapTip(
    words,
    Builder(
      builder: (context) => Icon(
        outcomeIcon(o.kind),
        key: key,
        color: context.maybeTone(switch (o.kind) {
          OutcomeKind.ok => Tone.success,
          // No colour: the icon takes the theme's muted one.
          OutcomeKind.queued => null,
          _ => Tone.danger,
        }),
        semanticLabel: words,
      ),
    ),
  );
}

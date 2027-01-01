/// A session's sheet: its details (name, cwd, id, the continuation link),
/// its transcript (polled while a turn runs, never after the sheet closes),
/// the prompt box with send or stop (a session whose claude runs in a board
/// tmux pane takes send typed into that pane), and its actions. Resume opens a
/// terminal on the PC, so only a wide (desktop) window offers it, as the
/// web page hides it on a phone. Delete fires on a long press only
/// (hold-to-confirm, as the board's confirm actions).
/// As a card's sheet it opens slim (kuhy, 2026-12-22): Claude's replies and
/// thinking over one row; more opens the actions, the model and the toggle
/// that brings the details, prompts and tool rows back.
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/model/sessions.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/sessions_feed.dart';
import 'package:todo_implementer/ui/board/image_attach.dart';
import 'package:todo_implementer/ui/board/new_task_draft.dart';
import 'package:todo_implementer/ui/load_progress.dart';
import 'package:todo_implementer/ui/sessions/session_buttons.dart';
import 'package:todo_implementer/ui/sessions/session_compose.dart';
import 'package:todo_implementer/ui/sessions/session_details.dart';
import 'package:todo_implementer/ui/sessions/session_glyphs.dart';
import 'package:todo_implementer/ui/sessions/session_prompt.dart';
import 'package:todo_implementer/ui/sessions/slim_bar.dart';
import 'package:todo_implementer/ui/sessions/transcript_view.dart';

export 'package:todo_implementer/ui/sessions/session_buttons.dart';

/// Runs a verb over ids and returns the answer (the page sends it).
typedef SessionPerform = Future<SessionOutcome> Function(
  SessionVerb verb,
  List<String> ids, {
  bool unmark,
});

/// Sends one session write kind (send, new, stop, answer) and returns the
/// answer (the page sends it, records a refusal and republishes on success).
typedef SessionCall = Future<SessionOutcome> Function(String kind, Json body);

/// The bottom sheet of one session.
class SessionSheet extends StatefulWidget {
  /// Creates the sheet.
  const new({
    required this.session,
    required this.perform,
    required this.call,
    required this.read,
    this.lists,
    this.queued,
    this.onOpen,
    super.key,
  });

  /// The session as it was when the sheet opened.
  final Session session;

  /// The page's list as it is now: the row's send and stop state follow it.
  final ValueListenable<SessionList?>? lists;

  /// Sends a request.
  final SessionPerform perform;

  /// Sends a session write kind.
  final SessionCall call;

  /// Reads transcript pages.
  final RelaySend read;

  /// The outbox as it is now (the unsent prompts); null keeps them in the
  /// sheet only.
  final List<Json> Function()? queued;

  /// Opens another session's sheet (the continuation link).
  final void Function(String id)? onOpen;

  @override
  State<SessionSheet> createState() => _SessionSheetState();
}

class _SessionSheetState extends State<SessionSheet> {
  LoadSteps? _load;
  bool _copied = false;
  LoadSteps? _talking;
  bool _sent = false;

  /// His Allow or Deny went in: its prompt hides until the list moves.
  bool _answered = false;

  /// The panel over the bar is open.
  bool _more = false;

  /// Details, prompts and tool rows show too.
  bool _all = false;
  SessionOutcome? _outcome;
  final _text = TextEditingController();
  late final _images = ImageAttach(_text);
  late final _draft = DraftKeeper.message(widget.session.id, _text, _images);
  late final _feed = TranscriptFeed(widget.session.id, widget.read);
  final List<String> _kept = [];
  Timer? _unsentTick;

  Session get _s {
    final id = widget.session.id;
    final list = widget.lists?.value?.sessions ?? const <Session>[];
    return list.where((s) => s.id == id).firstOrNull ?? widget.session;
  }

  @override
  void initState() {
    super.initState();
    widget.lists?.addListener(_moved);
    unawaited(_feed.open());
    if (widget.session.works) _feed.follow();
    _watchUnsent();
    unawaited(_draft.start((d) => _text.text = d.text));
  }

  @override
  void dispose() {
    widget.lists?.removeListener(_moved);
    _unsentTick?.cancel();
    _feed.dispose(); // stops the poll: nothing is read after the close
    _draft.dispose(); // what was not sent stays for the next open
    _images.dispose();
    _text.dispose();
    super.dispose();
  }

  void _moved() {
    if (_s.works) _feed.follow();
    setState(() => _sent = _answered = false);
  }

  List<String> _unsent() => switch (widget.queued) {
    final q? => unsentPrompts(q(), widget.session.id),
    null => _kept,
  };

  /// While prompts wait in the outbox, look again every poll interval;
  /// once they went out, read the turn they started.
  void _watchUnsent() {
    if (_unsentTick != null || _unsent().isEmpty) return;
    _unsentTick = Timer.periodic(_feed.every, (t) {
      if (!mounted) return t.cancel();
      if (_unsent().isEmpty) {
        t.cancel();
        _unsentTick = null;
        _feed.follow();
      }
      setState(() {});
    });
  }

  Future<void> _run(SessionVerb verb, {bool unmark = false}) async {
    final load = LoadSteps();
    setState(() {
      _load = load;
      _outcome = null;
    });
    final out = await load.run(
      () => widget.perform(verb, [widget.session.id], unmark: unmark),
    );
    if (!mounted) return;
    setState(() {
      _load = null;
      _outcome = out;
    });
  }

  Future<void> _talk(String kind, Json body, {String? prompt}) async {
    final load = LoadSteps();
    setState(() {
      _talking = load;
      _outcome = null;
    });
    final out = await load.run(() => widget.call(kind, body));
    final gone =
        kind == kSessionSend &&
        (out.kind == OutcomeKind.ok || out.kind == OutcomeKind.queued);
    if (gone) await _draft.sent();
    if (!mounted) {
      // closed before the answer: the next sheet shows what went out
      if (gone && out.kind == OutcomeKind.ok) _feed.follow(text: prompt ?? '');
      return;
    }
    setState(() {
      _talking = null;
      _outcome = out;
      if (gone) {
        _text.clear();
        _images.clear();
      }
      if (out.kind == OutcomeKind.ok) {
        _sent = kind == kSessionSend;
        _answered = kind == kSessionAnswer;
        _feed.follow(text: kind == kSessionSend ? prompt ?? '' : '');
      }
      if (out.kind == OutcomeKind.queued && widget.queued == null) {
        _kept.add(prompt ?? '');
      }
    });
    if (out.kind == OutcomeKind.queued) _watchUnsent();
  }

  Future<void> _send() async {
    final text = _text.text.trim();
    if (text.isEmpty) return await HapticFeedback.heavyImpact();
    final body = sendBody(widget.session.id, text, _images.inline());
    await _talk(kSessionSend, body, prompt: text);
  }

  Future<void> _answer(String ask, {required bool allow}) =>
      _talk(kSessionAnswer, answerBody(widget.session.id, ask, allow: allow));

  Future<void> _copy() async {
    await Clipboard.setData(ClipboardData(text: _s.resumeCommand));
    setState(() => _copied = true);
  }

  @override
  Widget build(BuildContext context) {
    final s = _s;
    final size = MediaQuery.sizeOf(context);
    final inset = MediaQuery.viewInsetsOf(context).bottom;
    final wide = size.width >= desktopWidth;
    final live = _load == null;
    final outcome = _outcome;
    return SafeArea(
      child: Padding(
        padding: EdgeInsets.fromLTRB(
          AppSpacing.md,
          0,
          AppSpacing.md,
          AppSpacing.md + inset,
        ),
        child: SizedBox(
          // the whole screen under the drag handle (kuhy, 2026-12-16)
          height: double.infinity,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (_all) SessionDetails(session: s, onOpen: widget.onOpen),
              const SizedBox(height: AppSpacing.sm),
              Expanded(
                child: TranscriptView(
                  feed: _feed,
                  unsent: _unsent(),
                  all: _all,
                ),
              ),
              if (s.asking case final asking? when !_answered)
                SessionPrompt(
                  asking: asking,
                  maxHeight: (size.height - inset) * 0.35,
                  onAnswer: _talking == null
                      ? (allow) => unawaited(_answer(asking.id, allow: allow))
                      : null,
                ),
              if (_more)
                Wrap(
                  spacing: AppSpacing.sm,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    if (wide)
                      sessionButton(
                        'resume',
                        Icons.terminal,
                        live && s.device == null
                            ? () => _run(SessionVerb.resume)
                            : null,
                      ),
                    sessionButton(
                      'copy',
                      _copied ? Icons.check : Icons.content_copy,
                      _copy,
                    ),
                    handoffButton(
                      live: live,
                      blocked: s.movable ? null : s.moveReason,
                      onRun: () => _run(SessionVerb.handoff),
                    ),
                    if (s.mark == SessionMark.manual)
                      sessionButton(
                        'unmark',
                        Icons.replay,
                        live
                            ? () => _run(SessionVerb.mark, unmark: true)
                            : null,
                      )
                    else if (!s.done)
                      sessionButton(
                        'mark',
                        Icons.task_alt,
                        live ? () => _run(SessionVerb.mark) : null,
                      ),
                    deleteButton(
                      live: live,
                      onConfirm: () => _run(SessionVerb.delete),
                    ),
                    if (s.model case final model?) modelChip(model),
                    ShowAllButton(
                      prefix: 'session',
                      all: _all,
                      marked: s.turnFailed || s.continuedBy != null,
                      onTap: () => setState(() => _all = !_all),
                    ),
                  ],
                ),
              if (_talking ?? _load case final load?)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: AppSpacing.xs),
                  child: LoadProgress(load, spoken: 'the session'),
                ),
              SessionCompose(
                session: s,
                text: _text,
                images: _images,
                load: _talking,
                sent: _sent,
                onSend: () => unawaited(_send()),
                onStop: () =>
                    unawaited(_talk(kSessionStop, stopBody(widget.session.id))),
                tail: [
                  if (outcome != null)
                    outcomeGlyph(outcome, key: const Key('session-outcome')),
                  MoreButton(
                    prefix: 'session',
                    open: _more,
                    spoken: s.turnFailed
                        ? '${spoken['failed']}: ${s.turn?.reason ?? ''}'
                        : s.continuedBy == null
                        ? ''
                        : '${spoken['continued']} another session',
                    onTap: () => setState(() => _more = !_more),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}

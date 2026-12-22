/// The card sheet, in the same format as a session's sheet (kuhy,
/// 2026-12-14: "I want ALL of the tasks to ALWAYS use the same format";
/// DOCS-term.md, "Every card in one format"): the title and one meta line
/// (status glyph, repo), the reason a Needs you card waits (`card_head.dart`),
/// the transcript of the card's Claude Code session (the note's own text until it has one), the message box with
/// send, and a row of the card's server actions. A card with no session yet
/// (Backlog) has its model and priority pickers where the message box goes;
/// a running one has its model and effort chips, a sliding line each (kuhy,
/// 2026-12-22: "i am not able to set effort level in todo implementrr mobile
/// app").
/// A card whose session takes messages is slim (kuhy, 2026-12-22: "bottom bar
/// should be one line even on mobile top bar should hide everything wxcept
/// claude reponses and thinking"): Claude's words over one row, attach, box,
/// send and more; more opens the chips, the actions and the show-all toggle.
/// Results come back over the relay; a refusal shows as its code glyph in
/// red.
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/site/site_relay.dart';
import 'package:todo_implementer/model/detail.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/sessions_feed.dart';
import 'package:todo_implementer/ui/board/action_bar.dart';
import 'package:todo_implementer/ui/board/card_head.dart';
import 'package:todo_implementer/ui/board/glyphs.dart';
import 'package:todo_implementer/ui/board/image_attach.dart';
import 'package:todo_implementer/ui/board/image_strip.dart';
import 'package:todo_implementer/ui/board/model_picker.dart';
import 'package:todo_implementer/ui/board/note_images.dart';
import 'package:todo_implementer/ui/board/priority_picker.dart';
import 'package:todo_implementer/ui/board/start_confirm.dart';
import 'package:todo_implementer/ui/sessions/slim_bar.dart';
import 'package:todo_implementer/ui/sessions/transcript_view.dart';
import 'package:todo_implementer/ui/track/track_page.dart';

/// Relay kind of a card action id (`spec-ok` -> `task_spec_ok`).
String kindOf(String actionId) => 'task_${actionId.replaceAll('-', '_')}';

/// The `task_detail` wait (T2314): a dead worker shows the failure glyph.
const kDetailPatience = Duration(seconds: 15);

/// Actions drawn in their own place (the message box's send, the pickers)
/// or not at all (`open` is a window on the PC: no relay kind; the spec
/// answers form went with the old drawer, as on the web; `done-when` is
/// its own field).
const _placed = {
  'model',
  'effort',
  'priority',
  'open',
  'send',
  'spec-answers',
  'done-when',
};

/// The sheet body for [card].
class CardSheet extends StatefulWidget {
  /// Creates the sheet.
  const new({
    required this.card,
    required this.relay,
    required this.onError,
    this.onDoneManually,
    super.key,
  });

  /// The card as the board drew it.
  final TaskCard card;

  /// Where actions go.
  final BoardRelay relay;

  /// Records a failure for the copy-errors action.
  final void Function(RelayFailed failure) onError;

  /// Runs Done manually for the card without the sheet: the sheet closes at
  /// the tap and the board shows the card in Done (`done_now.dart`).
  final Future<void> Function(TaskCard card)? onDoneManually;

  @override
  State<CardSheet> createState() => _CardSheetState();
}

/// The Done when input's question, as on the web drawer.
const doneWhy = 'Start needs a done line: how will you tell this is done?';

class _CardSheetState extends State<CardSheet> {
  final _message = TextEditingController();
  final _doneWhen = TextEditingController();
  final _doneFocus = FocusNode();
  late final _images = ImageAttach(_message);
  TaskDetail? _detail;
  TranscriptFeed? _feed;
  RelayFailed? _failure;

  /// The slim sheet's panel is open.
  bool _more = false;

  /// The slim sheet shows everything.
  bool _all = false;

  /// The card as the detail read it (fresher than the board's), once read.
  TaskCard? _fresh;

  TaskCard get _card => _fresh ?? widget.card;

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  @override
  void dispose() {
    _feed?.dispose(); // stops the poll: nothing is read after the close
    _images.dispose();
    _message.dispose();
    _doneWhen.dispose();
    _doneFocus.dispose();
    super.dispose();
  }

  /// Reads the card's detail: its session (for the transcript) and note.
  Future<void> _load() async {
    final out = await widget.relay.send('task_detail', {
      'card': widget.card.id,
    }, timeout: kDetailPatience);
    if (!mounted) return;
    switch (out) {
      case RelayOk(:final data):
        final detail = TaskDetail.fromJson(data);
        setState(() {
          _detail = detail;
          if (objOr(data, 'card') != null) _fresh = detail.card;
          _follow(detail.sessionId);
        });
      case final RelayFailed f:
        setState(() => _failure = f);
    }
  }

  /// Shows session [id]'s transcript; a new id swaps the feed.
  void _follow(String? id) {
    if (id == null || _feed?.id == id) return;
    _feed?.dispose();
    final feed = TranscriptFeed(id, widget.relay.send);
    _feed = feed;
    unawaited(feed.open());
  }

  Future<RelayOutcome> _send(String kind, Json args) =>
      widget.relay.send(kind, {'card': widget.card.id, 'args': args});

  Future<void> _settle(RelayOutcome out) async {
    if (out is RelayFailed) {
      widget.onError(out);
      if (mounted) setState(() => _failure = out);
      return;
    }
    if (mounted) await Navigator.of(context).maybePop();
  }

  Future<void> _run(CardAction a) async {
    setState(() => _failure = null);
    switch (a.id) {
      case 'copy-resume' || 'copy-fix':
        await Clipboard.setData(ClipboardData(text: a.value ?? ''));
        await HapticFeedback.selectionClick();
      case 'send':
        await _sendMessage(a);
      case 'done-when':
        await _saveDone(a);
      case 'done-manually' when widget.onDoneManually != null:
        unawaited(widget.onDoneManually!(_card));
        if (mounted) await Navigator.of(context).maybePop();
      case 'start':
        if (a.waits case final w? when !await confirmStart(context, w)) return;
        final out = await _send(kindOf(a.id), const {});
        // The demo's next step is here.
        await (widget.relay is SiteRelay ? _load() : _settle(out));
      default:
        await _settle(await _send(kindOf(a.id), const {}));
    }
  }

  /// A refused Start, with the Done when input offered, goes to that input.
  void _refused(CardAction a) {
    final offered = _card.actions.any((x) => x.id == 'done-when');
    if (a.id == 'start' && offered) _doneFocus.requestFocus();
  }

  /// Sends the message; the sheet stays and reads the turn.
  Future<void> _sendMessage(CardAction a) async {
    final text = _message.text.trim();
    if (text.isEmpty) return await HapticFeedback.heavyImpact();
    final (images, failed) = await _images.upload(
      (kind, body) => widget.relay.send(kind, body),
    );
    if (failed != null) return await _settle(failed);
    final out = await _send(kindOf(a.id), {
      'text': text,
      if (images.isNotEmpty) 'images': images,
    });
    if (out is RelayFailed) return await _settle(out);
    if (!mounted) return;
    _message.clear();
    _images.clear();
    _feed?.follow(text: text);
    await _load();
  }

  /// Saves Done when (56478566): the note gains a `Done:` line, so
  /// Start, which waited for it, goes; the sheet stays open to press it.
  Future<void> _saveDone(CardAction a) async {
    final text = _doneWhen.text.trim();
    if (text.isEmpty) return await HapticFeedback.heavyImpact();
    final out = await _send(kindOf(a.id), {'text': text});
    if (out is RelayFailed) return await _settle(out);
    if (!mounted) return;
    _doneWhen.clear();
    await _load();
  }

  /// The model and effort chips: [model] and [effort] pickers when offered.
  List<Widget> _pickers(CardAction? model, CardAction? effort) => [
    if (model != null)
      ModelPicker(
        action: model,
        onPick: (id) async =>
            await _settle(await _send('task_model', {'model': id})),
      ),
    if (effort != null)
      ModelPicker(
        action: effort,
        prefix: 'effort',
        onPick: (id) async =>
            await _settle(await _send('task_effort', {'effort': id})),
      ),
  ];

  /// The transcript, or the note (and its images) while there is no session.
  Widget _feedView(TaskCard card, {required bool all}) {
    final detail = _detail;
    if (widget.relay case final SiteRelay s) {
      return SiteStepView(relay: s, id: card.id, onChanged: _load);
    }
    if (_feed case final feed?) {
      return TranscriptView(feed: feed, all: all);
    }
    if (detail == null) {
      return _failure == null
          ? const Center(
              child: CircularProgressIndicator(semanticsLabel: 'Loading'),
            )
          : const SizedBox.shrink();
    }
    return SingleChildScrollView(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          NoteImages(images: card.images, relay: widget.relay),
          SelectableText(
            detail.body.isEmpty ? card.current : detail.body,
            key: const Key('sheet-note'),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final card = _card;
    final offers = {for (final a in card.actions) a.id: a};
    final failure = _failure;
    final glyph = failure == null
        ? null
        : failureGlyph(failure, key: const Key('sheet-failure'));
    // Slim from the first frame: only a card found to have no session, or
    // whose detail failed, keeps the full form.
    final slim =
        offers['send'] != null &&
        (_feed != null || (_detail == null && failure == null));
    final head = !slim || _all;
    final panel = !slim || _more;
    final actions = Wrap(
      spacing: AppSpacing.sm,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        ActionBar(
          actions: [
            for (final a in card.actions)
              if (!_placed.contains(a.id)) a,
          ],
          onRun: _run,
          onRefused: _refused,
        ),
        if (card.umbrella != null)
          IconButton(
            key: const Key('sheet-track'),
            tooltip: 'track',
            icon: const Icon(Icons.account_tree_outlined),
            onPressed: () => openTrackPage(context, widget.relay, card.id),
          ),
        if (slim)
          ShowAllButton(
            prefix: 'sheet',
            all: _all,
            onTap: () => setState(() => _all = !_all),
          )
        else
          ?glyph,
      ],
    );
    final inset = MediaQuery.viewInsetsOf(context).bottom;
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
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (head)
                CardHead(
                  card: card,
                  relay: widget.relay,
                  onError: widget.onError,
                ),
              const SizedBox(height: AppSpacing.sm),
              Expanded(child: _feedView(card, all: head)),
              if (offers['send'] case final send?) ...[
                if (panel)
                  for (final (i, pick) in _pickers(
                    offers['model'],
                    offers['effort'],
                  ).indexed)
                    SingleChildScrollView(
                      key: ValueKey('sheet-pickers-$i'),
                      scrollDirection: Axis.horizontal,
                      child: pick,
                    ),
                if (slim && panel) actions,
                ImageStrip(
                  // keyed: the box keeps its focus as the rows above change
                  key: const Key('sheet-strip'),
                  attach: _images,
                  prefix: 'sheet',
                  onSend: send.enabled ? () => _run(send) : null,
                  field: TextField(
                    key: const Key('send-text'),
                    controller: _message,
                    contentInsertionConfiguration: _images.paste,
                    minLines: 1,
                    maxLines: 5,
                  ),
                  trailing: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      if (slim) ?glyph,
                      ActionBar(actions: [send], onRun: _run),
                      if (slim)
                        MoreButton(
                          prefix: 'sheet',
                          open: _more,
                          alert: card.needs?.text ?? '',
                          onTap: () => setState(() => _more = !_more),
                        ),
                    ],
                  ),
                ),
              ] else ...[
                if (offers['done-when'] case final done?)
                  Row(
                    children: [
                      Expanded(
                        child: TextField(
                          key: const Key('done-when-text'),
                          controller: _doneWhen,
                          focusNode: _doneFocus,
                          minLines: 1,
                          maxLines: 3,
                          // kuhy, 2026-12-20: a bare flag field did not say
                          // why Start waits, nor that this is what it waits for.
                          decoration: InputDecoration(
                            prefixIcon: Icon(actionIcon(done.id)),
                            labelText: doneWhy,
                            hintText: 'e.g. the page shows the new menu',
                          ),
                        ),
                      ),
                      ActionBar(actions: [done], onRun: _run),
                    ],
                  ),
                ..._pickers(offers['model'], offers['effort']),
                ?priorityRow(offers['priority'], (p) async {
                  await _settle(await _send('task_priority', {'priority': p}));
                }),
              ],
              if (!slim) ...[const SizedBox(height: AppSpacing.sm), actions],
            ],
          ),
        ),
      ),
    );
  }
}

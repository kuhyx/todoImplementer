/// Edit a repo part's own title and text from the card sheet before the run
/// reaches it (856c0f0a). The server decides which parts are editable
/// (`parts[].edit`); a locked pencil wears the block badge and speaks its
/// reason. The text comes from `task_detail`, the save goes out as
/// `task_part_edit`, and the new title shows on the tap. The card sheet
/// draws it (kuhy, 2026-12-15: the one-format sheet had dropped it).
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/detail.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/ui/board/card_kinds.dart';
import 'package:todo_implementer/ui/board/glyphs.dart';
import 'package:todo_implementer/ui/board/part_draft.dart';
import 'package:todo_implementer/ui/load_progress.dart';

/// Under a draft whose part was changed elsewhere after it was begun.
const kPartMoved =
    'Your draft. The part has changed since: cancel, then edit, shows it.';

/// The parts of [card], each with its pencil, and the one open editor.
class PartEdits extends StatefulWidget {
  /// Creates the list.
  const new({
    required this.card,
    required this.relay,
    required this.onError,
    super.key,
  });

  /// A repo card (its [TaskCard.parts] are drawn).
  final TaskCard card;

  /// Where the detail read and the save go.
  final BoardRelay relay;

  /// Records a failure for the copy-errors action.
  final void Function(RelayFailed failure) onError;

  @override
  State<PartEdits> createState() => PartEditsState();
}

/// The list's state.
class PartEditsState extends State<PartEdits> {
  final _title = TextEditingController();
  final _body = TextEditingController();
  final _shown =
      <String, String>{}; // titles saved here, before the board says so
  final _named = <String, String>{}; // the server's title for a saved one
  String? _open;
  String? _busy;
  LoadSteps _load = LoadSteps();
  RelayFailed? _failure;
  PartText _from = (title: '', body: ''); // the open part's own text
  bool _moved = false; // it changed after the shown draft was begun

  @override
  void initState() {
    super.initState();
    _title.addListener(_keep);
    _body.addListener(_keep);
  }

  /// Every change of the open editor goes to its draft.
  void _keep() {
    final part = _open;
    if (part == null) return;
    final now = (title: _title.text, body: _body.text);
    unawaited(keepPartDraft(widget.card.id, part, (now: now, from: _from)));
  }

  @override
  void dispose() {
    _title.dispose();
    _body.dispose();
    super.dispose();
  }

  void _fail(RelayFailed out) {
    widget.onError(out);
    setState(() => _failure = out);
  }

  Future<void> _edit(RepoPart p) async {
    setState(() {
      _busy = p.id;
      _load = LoadSteps();
      _failure = null;
    });
    final out = await _load.run(
      () => widget.relay.send(
        'task_detail',
        detailBody(widget.card.id),
        timeout: kDetailPatience,
      ),
    );
    final draft = await loadPartDraft(widget.card.id, p.id);
    if (!mounted) return;
    setState(() => _busy = null);
    if (out is RelayFailed) _fail(out);
    final own = out is RelayOk
        ? (
            title: _shown[p.id] ?? p.titleSource ?? p.title,
            body: partBodies(out.data)[p.id] ?? '',
          )
        : draft?.from; // unread: only a draft can be shown
    if (own == null) return;
    _open = null; // the last part's draft stays as it was typed
    final (:title, :body) = draft?.now ?? own;
    _title.text = title;
    _body.text = body;
    setState(() {
      _from = draft?.from ?? own;
      _moved = draft != null && draft.from != own;
      _open = p.id;
    });
  }

  void _cancel(RepoPart p) {
    unawaited(dropPartDraft(widget.card.id, p.id));
    setState(() => _open = null);
  }

  Future<void> _save(RepoPart p) async {
    final title = _title.text.trim();
    if (title.isEmpty) return await HapticFeedback.heavyImpact();
    setState(() {
      _busy = p.id;
      _load = LoadSteps();
      _failure = null;
      _shown[p.id] = title;
      _named.remove(p.id);
    });
    final out = await _load.run(
      () => widget.relay.send('task_part_edit', {
        'card': widget.card.id,
        'args': {'part': p.id, 'title': title, 'body': _body.text},
      }),
    );
    // also when the sheet is closed by now
    if (out is RelayOk) await dropPartDraft(widget.card.id, p.id);
    if (!mounted) return;
    setState(() => _busy = null);
    if (out is RelayFailed) {
      _shown.remove(p.id);
      return _fail(out);
    }
    final named = partTitles((out as RelayOk).data)[p.id];
    setState(() {
      if (named != null) _named[p.id] = named;
      _open = null;
    });
  }

  /// The saved title shows until the board carries it; the server's own
  /// title drops image markdown, from the save's answer while the sheet's
  /// card is still the old one (T2614, T2619, T2621).
  String _label(RepoPart p) {
    final saved = _shown[p.id];
    return saved == null || saved == (p.titleSource ?? p.title)
        ? p.title
        : _named[p.id] ?? saved;
  }

  Widget _pencil(RepoPart p) {
    if (_busy == p.id) {
      return LoadRing(_load);
    }
    final button = IconButton(
      key: ValueKey('part-edit-${p.id}'),
      // A locked one's tooltip is its reason, shown on a tap (below).
      tooltip: p.editable ? 'edit' : null,
      icon: const Icon(Icons.edit_outlined),
      onPressed: p.editable && _busy == null ? () => _edit(p) : null,
    );
    return Semantics(
      label: ['Edit ${_label(p)}', ?p.reason].join(': '),
      button: true,
      enabled: p.editable,
      excludeSemantics: true,
      child: p.editable
          ? button
          : tapTip(
              p.reason ?? 'edit',
              key: ValueKey('part-edit-reason-${p.id}'),
              Badge(
                label: const Icon(Icons.block, size: AppSpacing.sm + 2),
                child: button,
              ),
            ),
    );
  }

  Widget _editor(RepoPart p) {
    final free = _busy == null;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        TextField(
          key: ValueKey('part-title-${p.id}'),
          controller: _title,
          enabled: free,
          maxLength: 200,
          decoration: const InputDecoration(prefixIcon: Icon(Icons.title)),
        ),
        TextField(
          key: ValueKey('part-body-${p.id}'),
          controller: _body,
          enabled: free,
          minLines: 3,
          maxLines: 10,
          decoration: InputDecoration(
            prefixIcon: const Icon(Icons.notes),
            helperText: _moved ? kPartMoved : null,
            helperMaxLines: 2,
          ),
        ),
        Row(
          mainAxisAlignment: MainAxisAlignment.end,
          children: [
            IconButton(
              key: ValueKey('part-cancel-${p.id}'),
              tooltip: 'cancel',
              icon: const Icon(Icons.close, semanticLabel: 'Cancel'),
              onPressed: free ? () => _cancel(p) : null,
            ),
            IconButton.filled(
              key: ValueKey('part-save-${p.id}'),
              tooltip: 'save',
              icon: const Icon(Icons.check, semanticLabel: 'Save'),
              onPressed: free ? () => _save(p) : null,
            ),
          ],
        ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final failure = _failure;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        for (final p in widget.card.parts) ...[
          Row(
            children: [
              if (p.suggested) ...[
                const SuggestedMark(),
                const SizedBox(width: AppSpacing.xs),
              ],
              Expanded(
                child: Text(_label(p), key: ValueKey('part-name-${p.id}')),
              ),
              _pencil(p),
            ],
          ),
          if (_busy == p.id) LoadProgress(_load, what: 'the part'),
          if (_open == p.id) _editor(p),
        ],
        if (failure != null)
          failureNote(failure, key: const Key('part-failure')),
      ],
    );
  }
}

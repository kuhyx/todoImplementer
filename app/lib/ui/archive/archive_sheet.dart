/// One note, whole: its text with the pictures it links, what closed it, and
/// the chips that reopen it, close it or give it another priority.
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/archive.dart';
import 'package:todo_implementer/sync/archive_feed.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/ui/archive/archive_glyphs.dart';
import 'package:todo_implementer/ui/archive/archive_spoken.dart';
import 'package:todo_implementer/ui/board/glyphs.dart' show failureNote;
import 'package:todo_implementer/ui/board/note_images.dart';
import 'package:todo_implementer/ui/board/priority_picker.dart'
    show priorityIcon;
import 'package:todo_implementer/ui/load_progress.dart';
import 'package:todo_implementer/ui/shade.dart';

/// The bottom sheet of one note.
class ArchiveSheet extends StatefulWidget {
  /// Creates the sheet of [note].
  const new({
    required this.note,
    required this.feed,
    required this.onOpen,
    super.key,
  });

  /// The note as it was when the sheet opened.
  final ArchiveNote note;

  /// Follows the note and changes it.
  final ArchiveFeed feed;

  /// Opens another note (the one that took this one in).
  final void Function(String id) onOpen;

  @override
  State<ArchiveSheet> createState() => _ArchiveSheetState();
}

class _ArchiveSheetState extends State<ArchiveSheet> {
  late ArchiveNote _note = widget.note;
  late List<NotePiece> _pieces = piecesOf(_note.text);
  LoadSteps? _load;
  RelayFailed? _failed;
  bool _copied = false;

  @override
  void initState() {
    super.initState();
    widget.feed.notes.addListener(_moved);
  }

  @override
  void dispose() {
    widget.feed.notes.removeListener(_moved);
    super.dispose();
  }

  void _moved() {
    final now = widget.feed.find(_note.id);
    if (now == null || identical(now, _note)) return;
    setState(() {
      if (now.text != _note.text) _pieces = piecesOf(now.text);
      _note = now;
    });
  }

  Future<void> _change({String? status, String? priority}) async {
    final load = LoadSteps();
    setState(() {
      _load = load;
      _failed = null;
    });
    final failed = await load.run(
      () => widget.feed.change(_note.id, status: status, priority: priority),
    );
    if (!mounted) return;
    setState(() {
      _load = null;
      _failed = failed;
    });
  }

  Future<void> _copy() async {
    await Clipboard.setData(ClipboardData(text: _note.text));
    if (mounted) setState(() => _copied = true);
  }

  @override
  Widget build(BuildContext context) {
    final muted = TextStyle(
      color: context.tone(Tone.muted),
      fontSize: AppTextSize.caption,
    );
    return SafeArea(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(
          AppSpacing.md,
          0,
          AppSpacing.md,
          AppSpacing.md,
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              [
                _note.id,
                if (_note.repo.isNotEmpty) _note.repo,
                if (_note.updated case final at?)
                  at.toIso8601String().substring(0, 10),
              ].join(' · '),
              style: muted,
            ),
            const SizedBox(height: AppSpacing.sm),
            Expanded(
              child: SelectionArea(
                child: ListView.builder(
                  key: const Key('archive-text'),
                  itemCount: _pieces.length,
                  itemBuilder: (_, i) => Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      if (_pieces[i].text.isNotEmpty) Text(_pieces[i].text),
                      NoteImages(
                        images: _pieces[i].images,
                        relay: widget.feed.relay,
                      ),
                    ],
                  ),
                ),
              ),
            ),
            if (_note.evidence.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(top: AppSpacing.sm),
                child: Text(
                  _note.evidence,
                  key: const Key('archive-evidence'),
                  maxLines: 4,
                  overflow: TextOverflow.ellipsis,
                  style: muted,
                ),
              ),
            if (_load case final load?) LoadProgress(load, spoken: 'the note'),
            if (_failed case final failed?)
              failureNote(failed, key: const Key('archive-failure')),
            const SizedBox(height: AppSpacing.sm),
            _bar(),
          ],
        ),
      ),
    );
  }

  Widget _bar() => Wrap(
    spacing: AppSpacing.md,
    runSpacing: AppSpacing.xs,
    crossAxisAlignment: WrapCrossAlignment.center,
    children: [
      _chips(
        'status',
        kNoteStatuses,
        _note.status,
        noteIcon,
        (s) => _change(status: s),
      ),
      _chips(
        'priority',
        kNotePriorities,
        _note.priority,
        priorityIcon,
        (p) => _change(priority: p),
      ),
      archiveButton(
        'copy',
        _copied ? Icons.check : Icons.content_copy,
        () => unawaited(_copy()),
      ),
      if (_note.into case final into? when widget.feed.find(into) != null)
        archiveButton('into', Icons.merge, () => widget.onOpen(into)),
    ],
  );

  Widget _chips(
    String id,
    List<String> values,
    String now,
    IconData Function(String) icon,
    Future<void> Function(String) onPick,
  ) => Semantics(
    label: spoken[id],
    container: true,
    child: Wrap(
      spacing: AppSpacing.xs,
      children: [
        for (final v in values)
          ChoiceChip(
            key: ValueKey('archive-$id-$v'),
            label: Icon(
              icon(v),
              semanticLabel: v,
              size: AppTextSize.title,
              color: v == now
                  ? Theme.of(context).colorScheme.onPrimary
                  : Theme.of(context).colorScheme.onSurface,
            ),
            showCheckmark: false,
            selected: v == now,
            onSelected: _load != null
                ? null
                : (_) {
                    if (v != now) unawaited(onPick(v));
                  },
          ),
      ],
    ),
  );
}

/// A session's transcript in its sheet: newest at the bottom, older pages
/// read as kuhy scrolls up. Prompts and replies show in full (kuhy's and
/// Claude's own words); a tool call is one line that a tap opens to its
/// input in full and its output (the "cut" glyph when the server cut it at
/// 4,000 characters); a sub-agent call opens to its prompt and final
/// result. Prompts still in the outbox show last, with the unsent glyph;
/// before them, messages sent that no prompt read holds yet, with the sent
/// glyph (Claude Code takes one typed mid-turn in at its next step).
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/transcript.dart';
import 'package:todo_implementer/sync/sessions_feed.dart';
import 'package:todo_implementer/ui/board/glyphs.dart' show failureGlyph;
import 'package:todo_implementer/ui/sessions/session_glyphs.dart';

/// The scrolling transcript of [feed], with [unsent] prompts at its end.
class TranscriptView extends StatefulWidget {
  /// Creates the view.
  const new({required this.feed, this.unsent = const [], super.key});

  /// The transcript.
  final TranscriptFeed feed;

  /// Prompts kept offline, oldest first.
  final List<String> unsent;

  @override
  State<TranscriptView> createState() => _TranscriptViewState();
}

class _TranscriptViewState extends State<TranscriptView> {
  /// Tool rows opened by a tap, by their tool_use id (or list position).
  final Set<String> _open = {};

  void _toggle(String key) => setState(() {
    if (!_open.remove(key)) _open.add(key);
  });

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: widget.feed,
    builder: (context, _) {
      final feed = widget.feed;
      final unsent = widget.unsent;
      if (!feed.loaded) {
        final head = switch (feed.failure) {
          final f? => failureGlyph(f, key: const Key('transcript-failure')),
          null => CircularProgressIndicator(
            key: const Key('transcript-wait'),
            semanticsLabel: spoken['wait'],
          ),
        };
        final sent = feed.sent;
        if (unsent.isEmpty && sent.isEmpty) return Center(child: head);
        // Offline, the transcript cannot be read, but the prompts kept for
        // the next sync still show: the sheet says they are unsent.
        return ListView(
          key: const Key('transcript'),
          reverse: true,
          padding: const EdgeInsets.symmetric(vertical: AppSpacing.xs),
          children: [
            for (var n = unsent.length - 1; n >= 0; n--) _unsent(n, unsent),
            for (var n = sent.length - 1; n >= 0; n--) _sent(n, sent),
            Padding(
              padding: const EdgeInsets.all(AppSpacing.md),
              child: Center(child: head),
            ),
          ],
        );
      }
      final entries = feed.entries;
      final sent = feed.sent;
      final older = feed.more ? 1 : 0;
      final count = unsent.length + sent.length + entries.length + older;
      // Reversed: index 0 is the newest, so the list opens at the bottom
      // and grows upwards as older pages arrive.
      return ListView.builder(
        key: const Key('transcript'),
        reverse: true,
        padding: const EdgeInsets.symmetric(vertical: AppSpacing.xs),
        itemCount: count,
        itemBuilder: (context, i) {
          if (i < unsent.length) {
            return _unsent(unsent.length - 1 - i, unsent);
          }
          final waiting = i - unsent.length;
          if (waiting < sent.length) {
            return _sent(sent.length - 1 - waiting, sent);
          }
          final at = entries.length - 1 - (waiting - sent.length);
          if (at < 0) {
            return _Older(key: ValueKey('older-${entries.length}'), feed: feed);
          }
          return _entry(entries[at], at);
        },
      );
    },
  );

  Widget _unsent(int n, List<String> unsent) => Padding(
    key: ValueKey('transcript-unsent-$n'),
    padding: const EdgeInsets.only(top: AppSpacing.xs),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Icon(
          Icons.cloud_upload_outlined,
          size: AppTextSize.body,
          color: AppPalette.mutedOnDark,
          semanticLabel: spoken['unsent'],
        ),
        const SizedBox(width: AppSpacing.xs),
        Expanded(child: _bubble(unsent[n], mine: true, muted: true)),
      ],
    ),
  );

  Widget _sent(int n, List<String> sent) => Padding(
    key: ValueKey('transcript-sent-$n'),
    padding: const EdgeInsets.only(top: AppSpacing.xs),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Icon(
          Icons.schedule_send_outlined,
          size: AppTextSize.body,
          color: AppPalette.mutedOnDark,
          semanticLabel: spoken['sent'],
        ),
        const SizedBox(width: AppSpacing.xs),
        Expanded(child: _bubble(sent[n], mine: true, muted: true)),
      ],
    ),
  );

  Widget _entry(TranscriptEntry e, int at) => switch (e.kind) {
    EntryKind.prompt => Padding(
      key: ValueKey('entry-$at'),
      padding: const EdgeInsets.only(top: AppSpacing.xs, left: AppSpacing.lg),
      child: _bubble(e.text, mine: true),
    ),
    EntryKind.reply || EntryKind.result => Padding(
      key: ValueKey('entry-$at'),
      padding: const EdgeInsets.only(top: AppSpacing.xs, right: AppSpacing.lg),
      child: _bubble(e.text, mine: false),
    ),
    EntryKind.tool => _tool(e, e.id ?? 'at-$at'),
  };

  Widget _bubble(String text, {required bool mine, bool muted = false}) =>
      Container(
        padding: const EdgeInsets.all(AppSpacing.sm),
        decoration: BoxDecoration(
          color: mine ? AppPalette.inkRaised2 : AppPalette.inkRaised1,
          borderRadius: BorderRadius.circular(AppRadius.md),
        ),
        child: SelectableText(
          text,
          style: TextStyle(
            fontSize: AppTextSize.caption,
            color: muted ? AppPalette.mutedOnDark : AppPalette.textOnDark,
          ),
        ),
      );

  Widget _tool(TranscriptEntry e, String key) {
    final open = _open.contains(key);
    const small = TextStyle(
      fontSize: AppTextSize.caption,
      color: AppPalette.mutedOnDark,
    );
    final head = [?e.name, if (e.text.isNotEmpty) e.text].join(': ');
    return Padding(
      key: ValueKey('tool-$key'),
      padding: const EdgeInsets.only(top: AppSpacing.xs),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          InkWell(
            key: ValueKey('tool-row-$key'),
            onTap: () => _toggle(key),
            child: Row(
              children: [
                Icon(
                  e.agent ? Icons.smart_toy_outlined : Icons.build_outlined,
                  size: AppTextSize.body,
                  color: e.error ? AppPalette.danger : AppPalette.mutedOnDark,
                ),
                const SizedBox(width: AppSpacing.xs),
                Expanded(
                  child: Text(
                    head,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: small.copyWith(fontFamily: 'monospace'),
                  ),
                ),
                if (e.cut)
                  Icon(
                    Icons.content_cut,
                    key: ValueKey('tool-cut-$key'),
                    size: AppTextSize.body,
                    color: AppPalette.warning,
                    semanticLabel: spoken['cut'],
                  ),
                Icon(
                  open ? Icons.expand_less : Icons.expand_more,
                  size: AppTextSize.body,
                  color: AppPalette.mutedOnDark,
                ),
              ],
            ),
          ),
          if (open)
            Container(
              key: ValueKey('tool-body-$key'),
              padding: const EdgeInsets.all(AppSpacing.sm),
              decoration: BoxDecoration(
                border: Border.all(color: AppPalette.lineDark),
                borderRadius: BorderRadius.circular(AppRadius.md),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  if (e.input case final input?) _mono(input, Icons.input),
                  if (e.output case final output?)
                    _mono(output, Icons.output, error: e.error),
                ],
              ),
            ),
        ],
      ),
    );
  }

  Widget _mono(String text, IconData icon, {bool error = false}) => Padding(
    padding: const EdgeInsets.only(bottom: AppSpacing.xs),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Icon(icon, size: AppTextSize.body, color: AppPalette.mutedOnDark),
        const SizedBox(width: AppSpacing.xs),
        Expanded(
          child: SelectableText(
            text,
            style: TextStyle(
              fontSize: AppTextSize.caption,
              fontFamily: 'monospace',
              color: error ? AppPalette.danger : AppPalette.textOnDark,
            ),
          ),
        ),
      ],
    ),
  );
}

/// The top row while older entries exist: built when kuhy scrolls near
/// it, it reads the page before.
class _Older extends StatefulWidget {
  const new({required this.feed, super.key});

  final TranscriptFeed feed;

  @override
  State<_Older> createState() => _OlderState();
}

class _OlderState extends State<_Older> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) unawaited(widget.feed.older());
    });
  }

  @override
  Widget build(BuildContext context) => Center(
    key: const Key('transcript-older'),
    child: Padding(
      padding: const EdgeInsets.all(AppSpacing.sm),
      child: SizedBox.square(
        dimension: AppSpacing.md,
        child: CircularProgressIndicator(
          strokeWidth: 2,
          semanticsLabel: spoken['older'],
        ),
      ),
    ),
  );
}

/// A session's transcript in its sheet: newest at the bottom, older pages
/// read as kuhy scrolls up. Prompts and replies show in full (kuhy's and
/// Claude's own words); a tool call is one line that a tap opens to its
/// input in full and its output (the "cut" glyph when the server cut it at
/// 4,000 characters); a sub-agent call opens to its prompt and final
/// result. Prompts still in the outbox show last, with the unsent glyph;
/// before them, messages sent that no prompt read holds yet, with the sent
/// glyph (Claude Code takes one typed mid-turn in at its next step).
/// Unless [TranscriptView.all], only Claude's replies and thinking show, with
/// those two kinds of waiting message, and a spinner while the turn runs
/// (kuhy, 2026-12-22: "hide everything wxcept claude reponses and thinking").
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/transcript.dart';
import 'package:todo_implementer/sync/sessions_feed.dart';
import 'package:todo_implementer/ui/board/glyphs.dart' show failureNote;
import 'package:todo_implementer/ui/load_progress.dart';
import 'package:todo_implementer/ui/sessions/session_glyphs.dart';
import 'package:todo_implementer/ui/shade.dart';

/// The scrolling transcript of [feed], with [unsent] prompts at its end.
class TranscriptView extends StatefulWidget {
  /// Creates the view.
  const new({
    required this.feed,
    this.unsent = const [],
    this.all = true,
    super.key,
  });

  /// The transcript.
  final TranscriptFeed feed;

  /// Prompts kept offline, oldest first.
  final List<String> unsent;

  /// Prompts and tool rows show too.
  final bool all;

  @override
  State<TranscriptView> createState() => _TranscriptViewState();
}

class _TranscriptViewState extends State<TranscriptView> {
  /// Tool rows opened by a tap, by their tool_use id (or list position).
  final Set<String> _open = {};

  void _toggle(String key) => setState(() {
    if (!_open.remove(key)) _open.add(key);
  });

  /// The places in [TranscriptFeed.entries] that show, oldest first. A whole
  /// session without a word of Claude's shows as it is, not as a blank.
  List<int> _shown(TranscriptFeed feed) {
    final every = [for (var i = 0; i < feed.entries.length; i++) i];
    if (widget.all) return every;
    final said = [
      for (final i in every)
        if (feed.entries[i].kind case EntryKind.reply || EntryKind.thinking) i,
    ];
    return said.isEmpty && !feed.more && !feed.running ? every : said;
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: widget.feed,
    builder: (context, _) {
      final feed = widget.feed;
      final unsent = widget.unsent;
      if (!feed.loaded) {
        final head = switch (feed.failure) {
          final f? => failureNote(f, key: const Key('transcript-failure')),
          null => LoadProgress(
            feed.first,
            key: const Key('transcript-wait'),
            spoken: 'the transcript',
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
      final shown = _shown(feed);
      final older = feed.more ? 1 : 0;
      // Without the tool rows nothing else says that the turn goes on.
      final working = feed.running && !widget.all ? 1 : 0;
      final count =
          working + unsent.length + sent.length + shown.length + older;
      // Reversed: index 0 is the newest, so the list opens at the bottom
      // and grows upwards as older pages arrive.
      return ListView.builder(
        key: const Key('transcript'),
        reverse: true,
        padding: const EdgeInsets.symmetric(vertical: AppSpacing.xs),
        itemCount: count,
        itemBuilder: (context, index) {
          if (index < working) return _Working(turnSteps(entries));
          final i = index - working;
          if (i < unsent.length) {
            return _unsent(unsent.length - 1 - i, unsent);
          }
          final waiting = i - unsent.length;
          if (waiting < sent.length) {
            return _sent(sent.length - 1 - waiting, sent);
          }
          final at = shown.length - 1 - (waiting - sent.length);
          if (at < 0) {
            return _Older(key: ValueKey('older-${entries.length}'), feed: feed);
          }
          return _entry(entries[shown[at]], shown[at]);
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
          color: context.shade(AppPalette.mutedOnDark),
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
          color: context.shade(AppPalette.mutedOnDark),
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
    EntryKind.thinking => Padding(
      key: ValueKey('thinking-$at'),
      padding: const EdgeInsets.symmetric(
        vertical: AppSpacing.xs,
        horizontal: AppSpacing.sm,
      ),
      child: SelectableText(
        e.text,
        style: TextStyle(
          fontSize: AppTextSize.caption,
          fontStyle: FontStyle.italic,
          color: context.shade(AppPalette.mutedOnDark),
        ),
      ),
    ),
    EntryKind.tool => _tool(e, e.id ?? 'at-$at'),
  };

  Widget _bubble(String text, {required bool mine, bool muted = false}) =>
      AppCard(
        // His own words carry the picked card's line.
        selected: mine,
        padding: const EdgeInsets.all(AppSpacing.sm),
        child: SelectableText(
          text,
          style: TextStyle(
            fontSize: AppTextSize.caption,
            color: muted
                ? context.shade(AppPalette.mutedOnDark)
                : context.shade(AppPalette.textOnDark),
          ),
        ),
      );

  Widget _tool(TranscriptEntry e, String key) {
    final open = _open.contains(key);
    final small = TextStyle(
      fontSize: AppTextSize.caption,
      color: context.shade(AppPalette.mutedOnDark),
    );
    final head = [?e.name, if (e.text.isNotEmpty) e.text].join(': ');
    return Padding(
      key: ValueKey('tool-$key'),
      padding: const EdgeInsets.only(top: AppSpacing.xs),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          AppCard(
            key: ValueKey('tool-row-$key'),
            onTap: () => _toggle(key),
            padding: const EdgeInsets.all(AppSpacing.xs),
            child: Row(
              children: [
                Icon(
                  e.agent ? Icons.smart_toy_outlined : Icons.build_outlined,
                  size: AppTextSize.body,
                  color: e.error
                      ? AppPalette.danger
                      : context.shade(AppPalette.mutedOnDark),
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
                  color: context.shade(AppPalette.mutedOnDark),
                ),
              ],
            ),
          ),
          if (open)
            AppCard(
              key: ValueKey('tool-body-$key'),
              padding: const EdgeInsets.all(AppSpacing.sm),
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
        Icon(
          icon,
          size: AppTextSize.body,
          color: context.shade(AppPalette.mutedOnDark),
        ),
        const SizedBox(width: AppSpacing.xs),
        Expanded(
          child: SelectableText(
            text,
            style: TextStyle(
              fontSize: AppTextSize.caption,
              fontFamily: 'monospace',
              color: error
                  ? AppPalette.danger
                  : context.shade(AppPalette.textOnDark),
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
      child: switch (widget.feed.olderLoad) {
        final load? => LoadProgress(load, spoken: 'older messages'),
        null => const SizedBox(height: AppSpacing.md),
      },
    ),
  );
}

/// Claude's turn goes on. Nobody knows how many steps it will take, so there is
/// no bar: the step it is at, the tool that runs and the time since the prompt.
class _Working extends StatefulWidget {
  const new(this.turn);

  final TurnSteps turn;

  @override
  State<_Working> createState() => _WorkingState();
}

class _WorkingState extends State<_Working> {
  final DateTime _seen = DateTime.now();
  late final Timer _tick;

  @override
  void initState() {
    super.initState();
    _tick = Timer.periodic(const Duration(seconds: 1), (_) => setState(() {}));
  }

  @override
  void dispose() {
    _tick.cancel();
    super.dispose();
  }

  String get _words {
    final (:steps, :tool, :since, :whole) = widget.turn;
    final time = loadTime(DateTime.now().difference(since ?? _seen));
    return [
      if (steps > 0)
        if (whole) 'step $steps' else 'step $steps+',
      ?tool,
      if (whole) time else '$time+',
    ].join(', ');
  }

  @override
  Widget build(BuildContext context) => Padding(
    key: const Key('transcript-working'),
    padding: const EdgeInsets.all(AppSpacing.sm),
    child: Row(
      children: [
        const Icon(Icons.hourglass_top, size: AppSpacing.md),
        const SizedBox(width: AppSpacing.xs),
        Expanded(
          child: Text(
            _words,
            semanticsLabel: spoken['working'],
            style: Theme.of(context).textTheme.bodySmall,
          ),
        ),
      ],
    ),
  );
}

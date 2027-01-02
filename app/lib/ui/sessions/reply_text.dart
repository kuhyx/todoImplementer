/// Claude's own words in a transcript, drawn from their markdown
/// (`model/markdown.dart`). The whole reply is one selection, which copies
/// with a line for each block.
library;

import 'package:design_system/design_system.dart';
import 'package:flutter/rendering.dart' show SelectedContent;
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/markdown.dart';
import 'package:todo_implementer/sync/open_url.dart';
import 'package:todo_implementer/ui/shade.dart';

/// [text] with its bold, lists, code and links drawn.
class ReplyText extends StatefulWidget {
  /// Creates the text.
  const new(this.text, {super.key});

  /// The reply as Claude wrote it.
  final String text;

  @override
  State<ReplyText> createState() => _ReplyTextState();
}

class _ReplyTextState extends State<ReplyText> {
  late List<MdBlock> _blocks = parseMarkdown(widget.text);

  @override
  void didUpdateWidget(ReplyText old) {
    super.didUpdateWidget(old);
    if (old.text != widget.text) _blocks = parseMarkdown(widget.text);
  }

  @override
  Widget build(BuildContext context) => SelectionArea(
    child: _Selected(
      between: '\n',
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          for (final (i, block) in _blocks.indexed)
            Padding(
              padding: EdgeInsets.only(
                left: AppSpacing.md * block.depth,
                top: i == 0 ? 0 : _gap(_blocks[i - 1], block),
              ),
              child: _block(block),
            ),
        ],
      ),
    ),
  );

  double _gap(MdBlock above, MdBlock block) =>
      above.kind == MdKind.item && block.kind == MdKind.item
      ? AppSpacing.xs
      : AppSpacing.sm;

  Widget _block(MdBlock block) => switch (block.kind) {
    MdKind.text => _words(block),
    MdKind.heading => Semantics(
      header: true,
      child: _words(block, size: AppTextSize.label),
    ),
    MdKind.item => _Selected(
      between: ' ',
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.baseline,
        textBaseline: TextBaseline.alphabetic,
        children: [
          ConstrainedBox(
            constraints: const BoxConstraints(minWidth: AppSpacing.md),
            child: Padding(
              padding: const EdgeInsets.only(right: AppSpacing.xs),
              child: Text(block.marker, style: _style()),
            ),
          ),
          Expanded(child: _words(block)),
        ],
      ),
    ),
    MdKind.code => AppWell(
      child: Text(
        block.runs.single.text,
        style: _style().copyWith(fontFamily: 'monospace'),
      ),
    ),
  };

  TextStyle _style({double size = AppTextSize.caption}) =>
      TextStyle(fontSize: size, color: context.tone(Tone.text));

  Widget _words(MdBlock block, {double size = AppTextSize.caption}) =>
      Text.rich(
        TextSpan(
          style: _style(size: size),
          children: [for (final run in block.runs) _span(run, size)],
        ),
      );

  InlineSpan _span(MdRun run, double size) {
    final style = TextStyle(
      fontWeight: run.bold ? FontWeight.bold : null,
      fontStyle: run.italic ? FontStyle.italic : null,
      fontFamily: run.code ? 'monospace' : null,
      backgroundColor: run.code ? context.shade(AppPalette.inkRaised2) : null,
    );
    final url = run.url;
    if (url == null) return TextSpan(text: run.text, style: style);
    final accent = context.tone(Tone.accent);
    // A widget, not a tap on the span: the keyboard reaches it.
    return WidgetSpan(
      alignment: PlaceholderAlignment.baseline,
      baseline: TextBaseline.alphabetic,
      // The line around it scales it already.
      child: MediaQuery.withNoTextScaling(
        child: Semantics(
          link: true,
          child: AppTap(
            onTap: () => openUrl(url),
            child: Text(
              run.text,
              style: style.copyWith(
                fontSize: size,
                color: accent,
                decoration: TextDecoration.underline,
                decorationColor: accent,
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Copies what is selected in [child] with [between] from one text to the
/// next. Flutter itself puts nothing there: two list items would be one word.
class _Selected extends StatefulWidget {
  const new({required this.between, required this.child});

  final String between;
  final Widget child;

  @override
  State<_Selected> createState() => _SelectedState();
}

class _SelectedState extends State<_Selected> {
  late final _Joined _joined = _Joined(widget.between);

  @override
  void dispose() {
    _joined.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) =>
      SelectionContainer(delegate: _joined, child: widget.child);
}

class _Joined extends StaticSelectionContainerDelegate {
  new(this.between);

  final String between;

  @override
  SelectedContent? getSelectedContent() {
    final parts = [
      for (final text in selectables) ?text.getSelectedContent()?.plainText,
    ];
    return parts.isEmpty
        ? null
        : SelectedContent(plainText: parts.join(between));
  }
}

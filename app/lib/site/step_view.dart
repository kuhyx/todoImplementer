/// The card sheet's middle in the browser demo: the six steps, the current
/// step's prompt to copy and reply to paste back, and what the earlier steps
/// gave.
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/site/site_flow.dart';
import 'package:todo_implementer/site/site_relay.dart';

/// Glyph and one word of each step.
const _steps = <String, (IconData, String)>{
  'spec': (Icons.question_mark, 'spec'),
  'plan': (Icons.checklist, 'plan'),
  'implement': (Icons.build_outlined, 'implement'),
  'live_check': (Icons.visibility_outlined, 'live check'),
  'checks': (Icons.rule, 'checks'),
  'ship': (Icons.local_shipping_outlined, 'ship'),
};

/// The view of card [id].
class SiteStepView extends StatefulWidget {
  /// Creates the view; [onChanged] rereads the sheet's card.
  const new({
    required this.relay,
    required this.id,
    required this.onChanged,
    super.key,
  });

  /// Holds the cards.
  final SiteRelay relay;

  /// The card shown.
  final String id;

  /// Called after a move.
  final Future<void> Function() onChanged;

  @override
  State<SiteStepView> createState() => _SiteStepViewState();
}

class _SiteStepViewState extends State<SiteStepView> {
  final _reply = TextEditingController();
  final _answers = <String, TextEditingController>{};
  String? _refusal;
  bool _copied = false;

  @override
  void dispose() {
    _reply.dispose();
    for (final c in _answers.values) {
      c.dispose();
    }
    super.dispose();
  }

  TextEditingController _answer(Json q) => _answers.putIfAbsent(
    str(q, 'id'),
    () => TextEditingController(text: str(q, 'answer')),
  );

  Future<void> _moved(SiteNote note, String? refusal) async {
    setState(() {
      _refusal = refusal;
      _copied = false;
    });
    if (refusal != null) return;
    _reply.clear();
    await widget.relay.changed(note);
    await widget.onChanged();
  }

  Future<void> _copy(String prompt) async {
    await Clipboard.setData(ClipboardData(text: prompt));
    if (mounted) setState(() => _copied = true);
  }

  Widget _stepper(SiteNote n) {
    final at = switch (n.stage) {
      'spec_wait' => 0,
      'shipped' => kSteps.length,
      final s => kSteps.indexOf(s),
    };
    return Row(
      mainAxisAlignment: MainAxisAlignment.spaceBetween,
      children: [
        for (final (i, step) in kSteps.indexed)
          Tooltip(
            message: _steps[step]!.$2,
            child: Icon(
              i < at ? Icons.check_circle_outline : _steps[step]!.$1,
              key: ValueKey('step-$step${i == at ? '-current' : ''}'),
              semanticLabel: _steps[step]!.$2,
              color: i == at
                  ? AppPalette.accent
                  : i < at
                  ? null
                  : AppPalette.lineDark,
            ),
          ),
      ],
    );
  }

  Widget _box(TextEditingController c, {required String name, int lines = 3}) =>
      TextField(
        key: Key(name),
        controller: c,
        minLines: lines,
        maxLines: 8,
        decoration: const InputDecoration(
          prefixIcon: Icon(Icons.content_paste, semanticLabel: 'paste'),
          isDense: true,
        ),
      );

  List<Widget> _asking(SiteNote n, String prompt) => [
    Container(
      constraints: const BoxConstraints(maxHeight: 140),
      padding: const EdgeInsets.all(AppSpacing.sm),
      decoration: BoxDecoration(
        border: Border.all(color: AppPalette.lineDark),
        borderRadius: BorderRadius.circular(AppSpacing.sm),
      ),
      child: SingleChildScrollView(
        child: SelectableText(
          prompt,
          key: const Key('step-prompt'),
          style: const TextStyle(fontSize: 13),
        ),
      ),
    ),
    IconButton.filledTonal(
      key: const Key('step-copy'),
      tooltip: 'copy',
      icon: Icon(_copied ? Icons.check : Icons.content_copy),
      onPressed: () => unawaited(_copy(prompt)),
    ),
    _box(_reply, name: 'step-reply'),
    IconButton.filled(
      key: const Key('step-apply'),
      tooltip: 'apply',
      icon: const Icon(Icons.input),
      onPressed: () => unawaited(_moved(n, applyReply(n, _reply.text))),
    ),
  ];

  List<Widget> _questions(SiteNote n) => [
    for (final q in n.questions) ...[
      Text(
        '${str(q, 'id')}  ${str(q, 'title')}',
        style: const TextStyle(fontWeight: FontWeight.bold),
      ),
      SelectableText(str(q, 'body')),
      if (str(q, 'recommendation').isNotEmpty)
        ActionChip(
          key: ValueKey('recommended-${str(q, 'id')}'),
          avatar: const Icon(Icons.arrow_forward, semanticLabel: 'recommended'),
          label: Text(str(q, 'recommendation'), maxLines: 3),
          onPressed: () => _answer(q).text = str(q, 'recommendation'),
        ),
      _box(_answer(q), name: 'answer-${str(q, 'id')}', lines: 1),
    ],
    IconButton.filled(
      key: const Key('step-apply'),
      tooltip: 'apply',
      icon: const Icon(Icons.input),
      onPressed: () => unawaited(
        _moved(
          n,
          applyAnswers(n, {
            for (final q in n.questions) str(q, 'id'): _answer(q).text,
          }),
        ),
      ),
    ),
  ];

  List<Widget> _checking(SiteNote n) => [
    _box(_reply, name: 'step-reply'),
    Wrap(
      spacing: AppSpacing.md,
      alignment: WrapAlignment.center,
      children: [
        for (final (passed, icon, tip) in const [
          (true, Icons.check, 'passed'),
          (false, Icons.close, 'failed'),
        ])
          IconButton.filledTonal(
            key: Key('checks-$tip'),
            tooltip: tip,
            icon: Icon(icon),
            onPressed: () {
              applyChecks(n, passed: passed, output: _reply.text);
              unawaited(_moved(n, null));
            },
          ),
      ],
    ),
  ];

  Widget _row(bool? ok, String text) => Row(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Icon(
        switch (ok) {
          true => Icons.check,
          false => Icons.close,
          null => Icons.schedule,
        },
        size: AppTextSize.body,
        semanticLabel: switch (ok) {
          true => 'done',
          false => 'not done',
          null => 'later',
        },
      ),
      const SizedBox(width: AppSpacing.sm),
      Expanded(child: SelectableText(text)),
    ],
  );

  List<Widget> _history(SiteNote n) => [
    if (n.stage != 'spec_wait')
      for (final q in n.questions)
        if (str(q, 'answer').isNotEmpty)
          SelectableText('${str(q, 'title')}: ${str(q, 'answer')}'),
    if (n.plan.isNotEmpty) ...[
      const Divider(),
      SelectableText(n.plan, key: const Key('step-plan')),
    ],
    if (n.selfCheck.isNotEmpty) ...[
      const Divider(),
      for (final r in n.selfCheck)
        _row(flag(r, 'done'), '${str(r, 'criterion')}  ${str(r, 'note')}'),
    ],
    if (n.live.isNotEmpty) ...[
      const Divider(),
      for (final r in n.live)
        _row(switch (str(r, 'state')) {
          'x' => true,
          '~' => null,
          _ => false,
        }, '${str(r, 'criterion')}  ${str(r, 'note')}'),
    ],
    if (n.checksOutput.isNotEmpty) ...[
      const Divider(),
      SelectableText(n.checksOutput),
    ],
  ];

  @override
  Widget build(BuildContext context) {
    final n = widget.relay.note(widget.id);
    if (n == null) return const SizedBox.shrink();
    final prompt = promptFor(n);
    final step = switch (n.stage) {
      'spec_wait' => _questions(n),
      'checks' => _checking(n),
      _ when prompt != null => _asking(n, prompt),
      _ => const <Widget>[],
    };
    return SingleChildScrollView(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: AppSpacing.sm,
        children: [
          _stepper(n),
          if (n.body.isNotEmpty)
            SelectableText(n.body, key: const Key('sheet-note')),
          ...step,
          if (_refusal case final why?)
            SelectableText(
              why,
              key: const Key('step-refusal'),
              style: const TextStyle(color: AppPalette.danger),
            ),
          ..._history(n),
        ],
      ),
    );
  }
}

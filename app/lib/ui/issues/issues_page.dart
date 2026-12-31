/// The free-model issue log of one task, read at once, then every 5 s.
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/issues.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/model/usage/format.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/page_address.dart';
import 'package:todo_implementer/ui/board/glyphs.dart';
import 'package:todo_implementer/ui/load_progress.dart';
import 'package:todo_implementer/ui/shade.dart';

/// How often the page reads the log again.
const kIssuesPoll = Duration(seconds: 5);

/// How long one read may take.
const kIssuesTimeout = Duration(seconds: 30);

/// Opens the issue log of [task] over the whole screen.
Future<void> openIssuesPage(
  BuildContext context,
  BoardRelay relay,
  String task,
) => Navigator.of(context).push(
  MaterialPageRoute<void>(
    settings: RouteSettings(name: issuesAddress(task)),
    builder: (_) => IssuesPage(relay: relay, task: task),
  ),
);

(IconData, Color, String) _glyph(IssueState? state) => switch (state) {
  null => (Icons.bug_report_outlined, AppPalette.textOnDark, 'all'),
  IssueState.open => (Icons.circle_outlined, AppPalette.warning, 'open'),
  IssueState.fixed => (Icons.check_circle_outline, AppPalette.success, 'fixed'),
  IssueState.raw => (Icons.article_outlined, AppPalette.mutedOnDark, 'raw'),
};

IconData _keyIcon(IssueKey key) => switch (key) {
  IssueKey.repo => Icons.folder_outlined,
  IssueKey.phase => Icons.sell_outlined,
  IssueKey.model => Icons.smart_toy_outlined,
};

/// The log of [task].
class IssuesPage extends StatefulWidget {
  /// Creates the page.
  const new({required this.relay, required this.task, super.key});

  /// The link to the PC.
  final BoardRelay relay;

  /// The task's card id.
  final String task;

  @override
  State<IssuesPage> createState() => _IssuesPageState();
}

class _IssuesPageState extends State<IssuesPage> {
  Timer? _timer;
  List<Issue>? _issues;
  RelayFailed? _failed;
  IssueQuery _query = const IssueQuery();

  @override
  void initState() {
    super.initState();
    unawaited(_read());
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  LoadSteps _wait = LoadSteps();

  Future<void> _read() async {
    if (_wait.isFinished) _wait = LoadSteps();
    final out = await _wait.run(
      () => widget.relay.send('task_issues', {
        'card': widget.task,
      }, timeout: kIssuesTimeout),
    );
    if (!mounted) return;
    setState(() {
      switch (out) {
        case RelayOk(:final data):
          _issues = parseLog(str(data, 'text'));
          _failed = null;
        case final RelayFailed f:
          _failed = f;
      }
    });
    _timer = Timer(kIssuesPoll, () => unawaited(_read()));
  }

  void _show(IssueQuery query) => setState(() => _query = query);

  Widget _stateButton(List<Issue> issues, IssueState? state) {
    final (icon, color, name) = _glyph(state);
    final count = state == null
        ? issues.length
        : issues.where((i) => i.state == state).length;
    return (_query.state == state ? IconButton.filled : IconButton.new)(
      key: Key('issues-$name'),
      tooltip: name,
      isSelected: _query.state == state,
      onPressed: () => _show(_query.withState(state)),
      icon: Badge.count(
        count: count,
        isLabelVisible: count > 0,
        // one-look: a count of tickets is no alert, so it is not the red dot
        backgroundColor: Theme.of(context).colorScheme.outline,
        textColor: Theme.of(context).colorScheme.onSurface,
        child: Icon(icon, color: context.shade(color)),
      ),
    );
  }

  Widget _pick(List<Issue> issues, IssueKey key) => PopupMenuButton<String>(
    key: Key('issues-pick-${key.name}'),
    tooltip: key.name,
    icon: Icon(
      _keyIcon(key),
      color: _query.picks.containsKey(key) ? AppPalette.accent : null,
    ),
    onSelected: (v) => _show(_query.pick(key, v.isEmpty ? null : v)),
    itemBuilder: (_) => [
      const PopupMenuItem(value: '', child: Icon(Icons.select_all)),
      for (final (value, count) in tally(issues, key))
        PopupMenuItem(value: value, child: Text('$value  $count')),
    ],
  );

  Widget _toolbar(List<Issue> issues) => Wrap(
    crossAxisAlignment: WrapCrossAlignment.center,
    children: [
      for (final s in [null, ...IssueState.values]) _stateButton(issues, s),
      for (final k in IssueKey.values) _pick(issues, k),
      IconButton(
        key: const Key('issues-order'),
        tooltip: 'time',
        icon: Icon(_query.oldest ? Icons.arrow_upward : Icons.arrow_downward),
        onPressed: () => _show(_query.flip()),
      ),
      SizedBox(
        width: 240,
        child: TextField(
          key: const Key('issues-search'),
          decoration: const InputDecoration(prefixIcon: Icon(Icons.search)),
          onChanged: (q) => _show(_query.find(q)),
        ),
      ),
    ],
  );

  Widget _list(List<Issue> issues) {
    final shown = _query.apply(issues);
    final now = DateTime.now().millisecondsSinceEpoch / 1000;
    return Column(
      children: [
        _toolbar(issues),
        Expanded(
          child: ListView.separated(
            padding: const EdgeInsets.all(AppSpacing.md).add(AppPage.room),
            itemCount: shown.length + 1,
            separatorBuilder: (_, _) => const Divider(),
            // the umbrella task these are issues of, then its issues
            itemBuilder: (_, i) => i == 0
                ? Text(
                    widget.task,
                    style: Theme.of(context).textTheme.titleMedium,
                  )
                : _IssueRow(issue: shown[i - 1], now: now),
          ),
        ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) => AppPage(
    name: widget.task,
    body: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        // a failed re-read, over the issues it could not replace
        if (_failed case final f? when _issues != null)
          failureGlyph(f, key: const Key('issues-failed')),
        Expanded(
          child: switch (_issues) {
            null when _failed == null => Center(child: LoadProgress(_wait)),
            null => Center(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  failureGlyph(_failed!, key: const Key('issues-failed')),
                  failureWords(_failed!),
                ],
              ),
            ),
            [] => const Center(
              child: Icon(
                Icons.check_circle_outline,
                key: Key('issues-none'),
                size: AppSpacing.xxl,
                color: AppPalette.success,
                semanticLabel: 'no issues logged',
              ),
            ),
            final issues => _list(issues),
          },
        ),
      ],
    ),
  );
}

/// One logged issue: its glyph, where and when, the symptom and the fix.
class _IssueRow extends StatelessWidget {
  new({required this.issue, required this.now})
    : super(key: Key('issue-${issue.line}'));

  final Issue issue;
  final double now;

  @override
  Widget build(BuildContext context) {
    final muted = TextStyle(color: context.shade(AppPalette.mutedOnDark));
    final (icon, color, name) = _glyph(issue.state);
    final ts = issue.ts;
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: AppSpacing.sm,
      children: [
        Icon(icon, color: context.shade(color), semanticLabel: name),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (ts != null)
                Text(
                  [
                    duration(now - ts),
                    issue.child,
                    issue.phase,
                    if (issue.model.isNotEmpty) issue.model,
                  ].join(' · '),
                  style: muted,
                ),
              SelectableText(issue.symptom),
              if (issue.action.isNotEmpty)
                SelectableText(issue.action, style: muted),
            ],
          ),
        ),
      ],
    );
  }
}

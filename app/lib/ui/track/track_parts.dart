/// The pieces of the tracking view of one umbrella run
/// (`contracts/track.schema.json`): head, rounds, children, issue groups.
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/model/usage/format.dart';
import 'package:todo_implementer/ui/board/glyphs.dart';
import 'package:todo_implementer/ui/shade.dart';

/// Which rows and groups are open; the view keeps it over re-reads.
typedef Expand = ({bool Function(String) has, void Function(String) toggle});

const _buckets = {
  'done': (Icons.check_circle_outline, AppPalette.success),
  'running': (Icons.play_circle_outline, AppPalette.accent),
  'queued': (Icons.schedule, AppPalette.mutedOnDark),
  'failed': (Icons.error_outline, AppPalette.danger),
};

const _steps = {
  'manager': 'The manager and its free workers are at work',
  'checks': 'The server runs the checks',
  'verdict': 'The server judges the round',
};

/// A child's verdict glyph and colour.
(IconData, Color) verdictGlyph(String verdict) => switch (verdict) {
  'clean' => (Icons.check, AppPalette.success),
  'coached' => (Icons.school_outlined, AppPalette.accent),
  'fixed' => (Icons.build_outlined, AppPalette.warning),
  'escalate' => (Icons.trending_up, AppPalette.danger),
  _ => (Icons.bolt, AppPalette.mutedOnDark),
};

/// A glyph with an optional value; [label] is its tooltip.
Widget stat(IconData icon, String label, {Object? value, Color? color}) =>
    tapTip(
      label,
      Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Builder(
            builder: (context) => Icon(
              icon,
              size: 16,
              color: color == null ? null : context.shade(color),
              semanticLabel: label,
            ),
          ),
          if (value != null) ...[const SizedBox(width: 4), Text('$value')],
        ],
      ),
    );

/// Why the run or a child rests, and for how long still at [now] (epoch s).
Widget restingStat(Json resting, double now) {
  final until = numOf(resting, 'until');
  return stat(
    Icons.bedtime_outlined,
    'Resting: ${str(resting, 'kind')}',
    value: until > now ? duration(until - now) : null,
    color: AppPalette.warning,
  );
}

/// Progress: one segment per child, then the counts and the round's step.
class TrackHead extends StatelessWidget {
  /// Creates the head of [track] at [now] (epoch seconds).
  const new({required this.track, required this.now, super.key});

  /// The `GET /api/umbrella/<card>` body.
  final Json track;

  /// The current time.
  final double now;

  @override
  Widget build(BuildContext context) {
    final counts = objOr(track, 'counts') ?? const <String, dynamic>{};
    final round = objOr(track, 'round');
    final resting = objOr(track, 'resting');
    final eta = objOr(track, 'eta') ?? const <String, dynamic>{};
    final issues = intOr(counts, 'issues') ?? 0;
    final needs = intOr(track, 'needs') ?? 0;
    final at = _steps.keys.toList().indexOf(str(round ?? const {}, 'step'));
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Semantics(
          label: '${intOr(counts, 'done')} of ${intOr(counts, 'total')} done',
          child: Row(
            children: [
              for (final MapEntry(:key, :value) in _buckets.entries)
                for (var i = 0; i < (intOr(counts, key) ?? 0); i++)
                  Expanded(
                    child: Container(
                      key: Key('bar-$key-$i'),
                      height: 4,
                      margin: const EdgeInsets.symmetric(horizontal: 1),
                      color: context.shade(value.$2),
                    ),
                  ),
            ],
          ),
        ),
        const SizedBox(height: AppSpacing.sm),
        Wrap(
          spacing: AppSpacing.md,
          runSpacing: AppSpacing.sm,
          children: [
            for (final MapEntry(:key, :value) in _buckets.entries)
              if (intOr(counts, key) case final n? when n > 0)
                stat(value.$1, key, value: n, color: value.$2),
            if (needs > 0)
              stat(
                Icons.pan_tool_outlined,
                'Needs you',
                value: needs,
                color: AppPalette.warning,
              ),
            if (resting != null) restingStat(resting, now),
            stat(
              Icons.timer_outlined,
              'Estimated time left',
              value: duration(eta['seconds'] as num?),
            ),
            stat(
              Icons.loop,
              'Round',
              value: intOr(round ?? const {}, 'n') ?? intOr(counts, 'round'),
            ),
            stat(
              Icons.width_normal_outlined,
              'Round width',
              value:
                  intOr(round ?? const {}, 'width') ?? intOr(counts, 'width'),
            ),
            if (round != null)
              tapTip(
                _steps[str(round, 'step')] ?? str(round, 'step'),
                Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    for (var i = 0; i < _steps.length; i++)
                      Icon(
                        i <= at ? Icons.circle : Icons.circle_outlined,
                        size: 12,
                        color: i == at ? AppPalette.accent : null,
                      ),
                  ],
                ),
              ),
            if (issues > 0)
              stat(
                Icons.bug_report_outlined,
                'Free-model issues',
                value: issues,
              ),
          ],
        ),
      ],
    );
  }
}

/// Past rounds, oldest first: width, time taken, a glyph per child.
class TrackRounds extends StatelessWidget {
  /// Creates the strip.
  const new({required this.rounds, super.key});

  /// The `rounds` rows.
  final List<Json> rounds;

  String _why(Json c) => [
    '${str(c, 'repo')}: ${str(c, 'verdict')}',
    if (str(c, 'detail').isNotEmpty) str(c, 'detail'),
    if (!flag(c, 'ok')) 'did not count',
    if (!flag(c, 'free')) 'not a free worker',
  ].join(', ');

  Widget _chip(Json c) {
    final (icon, color) = verdictGlyph(str(c, 'verdict'));
    return stat(
      icon,
      _why(c),
      color: flag(c, 'ok') ? color : AppPalette.danger,
    );
  }

  Widget _column(Json r) {
    final width = intOr(r, 'width') ?? 0;
    final next = intOr(r, 'next') ?? 0;
    final started = numOf(r, 'started');
    final ended = numOf(r, 'ended');
    return Column(
      key: Key('round-${intOr(r, 'n')}'),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        stat(
          Icons.width_normal_outlined,
          'Round ${intOr(r, 'n')} width',
          value: width,
        ),
        if (next > width)
          stat(Icons.trending_up, 'The next round is wider', value: next),
        if (started > 0 && ended > 0)
          stat(
            Icons.schedule,
            'The round took',
            value: duration(ended - started),
          ),
        Wrap(
          spacing: 4,
          children: [for (final c in objs(r, 'children')) _chip(c)],
        ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) => SingleChildScrollView(
    scrollDirection: Axis.horizontal,
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: AppSpacing.md,
      children: [for (final r in rounds) _column(r)],
    ),
  );
}

/// One child: a tap shows its last issue and error.
class TrackKid extends StatelessWidget {
  /// Creates the row; [onLog] opens the worker log.
  const new({
    required this.kid,
    required this.now,
    required this.expand,
    required this.onLog,
    super.key,
  });

  /// The `kids` row.
  final Json kid;

  /// The current time (epoch seconds).
  final double now;

  /// The open rows.
  final Expand expand;

  /// Opens the log of this child's worker.
  final VoidCallback onLog;

  @override
  Widget build(BuildContext context) {
    final id = str(kid, 'id');
    final status = str(kid, 'status');
    final last = objOr(kid, 'last_issue');
    final error = strOr(kid, 'error');
    final resting = objOr(kid, 'resting');
    final verdict = strOr(kid, 'verdict');
    final hasMore = last != null || error != null;
    int n(String key) => intOr(kid, key) ?? 0;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        ListTile(
          dense: true,
          contentPadding: EdgeInsets.zero,
          onTap: hasMore ? () => expand.toggle(id) : null,
          leading: Icon(
            Icons.circle,
            size: 12,
            color: context.shade(statusColor(status)),
            semanticLabel: status,
          ),
          title: Text(str(kid, 'repo'), overflow: TextOverflow.ellipsis),
          subtitle: Wrap(
            spacing: AppSpacing.sm,
            children: [
              if (kid['elapsed'] case final num s)
                stat(Icons.schedule, 'Elapsed', value: duration(s)),
              if (n('issues') > 0)
                stat(
                  Icons.bug_report_outlined,
                  'Free-model issues',
                  value: n('issues'),
                ),
              if (resting != null) restingStat(resting, now),
              if (flag(kid, 'free')) stat(Icons.money_off, 'Free worker'),
              if (n('attempts') > 0)
                stat(Icons.replay, 'Worker runs', value: n('attempts')),
              if (n('killed') > 0)
                stat(
                  Icons.dangerous_outlined,
                  'Worker runs killed by a signal',
                  value: n('killed'),
                ),
              if (verdict != null)
                stat(
                  verdictGlyph(verdict).$1,
                  verdict,
                  color: verdictGlyph(verdict).$2,
                ),
            ],
          ),
          trailing: flag(kid, 'log')
              ? IconButton(
                  key: Key('log-$id'),
                  tooltip: 'worker log',
                  icon: const Icon(Icons.article_outlined),
                  onPressed: onLog,
                )
              : null,
        ),
        if (hasMore && expand.has(id))
          Padding(
            key: Key('kid-detail-$id'),
            padding: const EdgeInsets.only(bottom: AppSpacing.sm),
            child: SelectableText(
              [
                if (last != null)
                  [
                    str(last, 'phase'),
                    ?strOr(last, 'model'),
                    str(last, 'symptom'),
                  ].join(' · '),
                ?error,
              ].join('\n'),
            ),
          ),
      ],
    );
  }
}

/// Issues of one phase and model: the counts, on tap the raw lines.
class TrackIssueGroup extends StatelessWidget {
  /// Creates the group.
  const new({required this.group, required this.expand, super.key});

  /// The `issues.groups` row.
  final Json group;

  /// The open groups.
  final Expand expand;

  @override
  Widget build(BuildContext context) {
    final name = [str(group, 'phase'), ?strOr(group, 'model')].join(' · ');
    final fixed = intOr(group, 'fixed') ?? 0;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        ListTile(
          key: Key('issue-$name'),
          dense: true,
          contentPadding: EdgeInsets.zero,
          onTap: () => expand.toggle('issue:$name'),
          title: Text(name),
          trailing: Row(
            mainAxisSize: MainAxisSize.min,
            spacing: AppSpacing.sm,
            children: [
              stat(
                Icons.bug_report_outlined,
                'Issues',
                value: intOr(group, 'count'),
              ),
              if (fixed > 0)
                stat(
                  Icons.build_outlined,
                  'Fixed by the manager',
                  value: fixed,
                ),
            ],
          ),
        ),
        if (expand.has('issue:$name'))
          SelectableText(strs(group, 'lines').join('\n')),
      ],
    );
  }
}

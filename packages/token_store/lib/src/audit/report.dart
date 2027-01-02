/// The report of one window, for reading and for the next run.
/// Python: `tokens/audit/report.py`.
///
/// It names folders and tools, never what is in a prompt or a file.
library;

import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/audit/axes.dart';
import 'package:token_store/src/audit/model.dart';
import 'package:token_store/src/audit/records.dart';
import 'package:token_store/src/audit/table.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

const int _top = 12;
const int _second = 1000000;

/// [moment] as Python's `datetime.now(tz=UTC).isoformat()`.
String stampText(DateTime moment) {
  final utc = moment.toUtc();
  final micros = '${utc.microsecondsSinceEpoch % _second}'.padLeft(6, '0');
  return '${utc.toIso8601String().substring(0, 19)}.$micros+00:00';
}

/// What the next run compares itself with.
Json snapshotOf(Axes axes, Window window, int sessions, DateTime now) => {
  'generated': stampText(now),
  'window': {'since': window.$1, 'until': window.$2},
  'sessions': sessions,
  'turns': axes.totals.turns,
  'weighted_total': roundHalfEven(axes.totals.weightedTokens),
  'raw': axes.totals.byKind,
  'image_cost': roundHalfEven(axes.imageCost),
  'image_reads': axes.images.count,
  'cold_start_tokens': axes.coldStart.total.truncate(),
  'cold_starts': axes.coldStart.count,
  'long_sessions': axes.longSessions.count,
  'long_session_cost': roundHalfEven(axes.longSessions.total),
  'sidechain_cost': roundHalfEven(axes.sidechain.total),
  'projects': Map.fromEntries(axes.projects.ranked(_top)),
  'mcp_calls': axes.servers,
  'skills': axes.skills,
  'tool_messages': axes.batching.messages,
  'batched_messages': axes.batching.batched,
  'batched_calls': axes.batching.calls,
};

String _minute(double stamp) => DateTime.fromMillisecondsSinceEpoch(
  (stamp * 1000).floor(),
  isUtc: true,
).toIso8601String().substring(0, 16).replaceFirst('T', ' ');

String _count(int value) => commasIn('$value');

class _Report {
  const new(this.axes, this.sessions);

  final Axes axes;
  final List<AuditSession> sessions;

  double get _total => axes.totals.weightedTokens;

  String _part(num part) => _total == 0 ? 'n/a' : percentOf(part / _total, 1);

  String _cost(double cost) => '${_part(cost)} (${fixedWithCommas(cost)})';

  List<String> _drivers() {
    final Axes(:images, :longSessions, :coldStart, :sidechain) = axes;
    return tableOf(
      const ['driver', 'share of weighted cost'],
      [
        [
          'Images re-sent in context (${_count(images.count)} reads)',
          _cost(axes.imageCost),
        ],
        [
          'Sessions over $kLongSession turns (${longSessions.count})',
          _cost(longSessions.total),
        ],
        [
          'Cold-start prefix (${coldStart.count} starts)',
          '${fixedWithCommas(coldStart.total)} raw tokens cached',
        ],
        [
          'Subagent sidechains (${sidechain.count} turns)',
          _cost(sidechain.total),
        ],
      ],
    );
  }

  List<String> _batching() {
    final Batching(:messages, :batched, :calls, :share, :perMessage) =
        axes.batching;
    if (messages == 0) return const ['_No tool calls in this window._'];
    return [
      [
        '**${_count(batched)} of ${_count(messages)} tool messages carried',
        'more than one call (${percentOf(share, 1)})** — ${_count(calls)}',
        'calls, ${pythonFixed(perMessage, 2)} per message.',
      ].join(' '),
      '',
      'Every unbatched call re-sends the whole context to earn one result.',
    ];
  }

  List<String> _counts(Map<String, int> counts, String name, String what) =>
      tableOf(
        [name, what],
        [
          if (counts.isEmpty) ['(none invoked)', '0'],
          for (final MapEntry(:key, :value) in counts.ranked())
            [key, _count(value)],
        ],
      );

  String _turnsOf(AuditSession session) => _count(session.turns.length);

  List<String> _sessions() => tableOf(
    const ['session', 'weighted cost'],
    [
      for (final session in sortedBy(
        sessions,
        (a, b) => b.cost.compareTo(a.cost),
      ).take(_top))
        [
          [
            '`${firstOf(session.id, 8)}` (${_turnsOf(session)} turns',
            'max ctx ${_count(session.maxContext)})',
          ].join(', '),
          _cost(session.cost),
        ],
    ],
  );

  String get _footer => [
    '_Image cost is an estimate: ${fixedWithCommas(axes.images.total)} tokens',
    'were read once, then re-sent as cache-read on every later turn until',
    'compaction. It is excluded from the reconciled totals above, which come',
    "only from the API's reported usage._",
  ].join(' ');

  List<String> render(Window window) => [
    ...['# Claude Code token audit', ''],
    'Window: ${_minute(window.$1)} - ${_minute(window.$2)} UTC',
    [
      'Sessions: ${sessions.length}',
      'assistant turns: ${_count(axes.totals.turns)}',
    ].join(' | '),
    ...['', '## Totals', ''],
    ...['**Cost-weighted total: ${fixedWithCommas(_total)}**', ''],
    ...tableOf(
      const ['raw token class', 'count'],
      [
        for (final kind in kWeights.keys)
          [kind, _count(axes.totals.byKind[kind] ?? 0)],
      ],
    ),
    ...['', '## Ranked drivers', '', ..._drivers()],
    ...['', '## Projects', ''],
    ...tableOf(
      const ['working directory', 'weighted cost'],
      [
        for (final MapEntry(:key, :value) in axes.projects.ranked(_top))
          [key, '${_part(value)} (${_count(value)})'],
      ],
    ),
    ...['', '## Tool result payloads (estimated tokens returned)', ''],
    ...tableOf(
      const ['tool', 'result tokens'],
      [
        for (final MapEntry(:key, :value) in axes.toolTokens.ranked(_top))
          [key, '${_count(value)} over ${_count(axes.toolCalls[key]!)} calls'],
      ],
    ),
    ...['', '## Tool-call batching', '', ..._batching()],
    ...['', '## MCP servers invoked', ''],
    ..._counts(axes.servers, 'server', 'calls'),
    ...['', '## Skills invoked', ''],
    ..._counts(axes.skills, 'skill', 'invocations'),
    ...['', '## Most expensive sessions', '', ..._sessions()],
    ...['', _footer],
  ];
}

/// The lines of the report on the [sessions] in [window].
List<String> reportLines(
  Axes axes,
  List<AuditSession> sessions,
  Window window,
) => _Report(axes, sessions).render(window);

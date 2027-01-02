/// The levers that the numbers of a snapshot ask for.
/// Python: `tokens/audit/recommend.py`.
///
/// Whether a number is over its line is decided here; which lever suits the
/// user is decided by who reads the table.
library;

import 'dart:math';

import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/audit/table.dart';
import 'package:token_store/src/levers.dart';
import 'package:token_store/src/numbers.dart';
import 'package:token_store/src/record.dart';

const double _subagentShare = 0.15;
const double _opusShare = 0.5;
const double _overBudgetShare = 0.2;
const double _homeShare = 0.2;
const double _leastBatching = 1.15;
const double _bigResults = 0.25;
const double _prefixGrowth = 0.05;
const double _imageShare = 0.03;

// A call over budget costs about 2.4 times a fresh one.
const double _overBudgetWaste = 0.58;

/// One change that could pay off; [perDay] is what it saves in dollars.
typedef Lever = ({
  String category,
  String title,
  String evidence,
  String action,
  double? perDay,
});

/// [lever] as the snapshot keeps it. The metric joins it with the ledger.
Json leverJson(Lever lever) => {
  'category': lever.category,
  'title': lever.title,
  'evidence': lever.evidence,
  'action': lever.action,
  'est_usd_per_day': lever.perDay,
  'metric': kTitleMetric[lever.title] ?? '',
};

class _Rules {
  const new(this._metrics, this._before);

  final Json _metrics;
  final Json? _before;

  double _of(String key) => doubleOf(_metrics[key]) ?? 0;

  String _part(String key) => percentOf(_of(key));

  Lever? get _subagents {
    if (_of('subagent_usd_share') < _subagentShare) return null;
    if (_of('subagent_opus_usd_share') < _opusShare) return null;
    final saving = _of('subagent_sonnet_saving_usd');
    final days = _of('usd_total') / max(_of('usd_per_day'), 1e-9);
    return (
      category: 'cheaper agents',
      title: 'Opus runs most subagent work',
      evidence:
          'subagents ${_part('subagent_usd_share')} of spend, '
          '${_part('subagent_opus_usd_share')} of that on Opus; '
          're-priced at Sonnet the same turns cost '
          '\$${fixedWithCommas(saving, 2)} less',
      action:
          'route coverage/test/search agents to the Sonnet-pinned agent '
          'definitions; keep implementers on the default',
      perDay: days == 0 ? null : saving / days,
    );
  }

  Lever? get _length {
    final share = _of('over_budget_usd_share');
    if (share <= _overBudgetShare) return null;
    return (
      category: 'session length',
      title: 'Calls over the context budget',
      evidence:
          '${percentOf(share)} of spend ran with context above'
          " the gate's budget",
      action:
          'check the context gate fires (hook log) and that handoffs are '
          'being written; lower the budget if they are',
      perDay: _of('usd_per_day') * share * _overBudgetWaste,
    );
  }

  Lever? get _home {
    if (_of('home_cwd_usd_share') <= _homeShare) return null;
    return (
      category: 'prompt habits',
      title: 'Sessions started in ~',
      evidence:
          '${_part('home_cwd_usd_share')} of spend had cwd=~ '
          '(no repo CLAUDE.md, so agents explore to find commands)',
      action:
          'start claude inside the repo; add exact run/test commands to each'
          " repo's CLAUDE.md",
      perDay: null,
    );
  }

  Lever? get _batching {
    final ratio = _of('batching_calls_per_msg');
    if (ratio <= 0 || ratio >= _leastBatching) return null;
    return (
      category: 'agent mechanics',
      title: 'Independent tool calls not batched',
      evidence: '${pythonFixed(ratio, 2)} calls per tool message',
      action:
          'batch-nudge hook is not moving this; prefer scripts that run '
          'a whole read-only chain and report once',
      perDay: null,
    );
  }

  Lever? get _bash {
    if (_of('bash_big_result_share') <= _bigResults) return null;
    return (
      category: 'agent mechanics',
      title: 'Large Bash results',
      evidence:
          '${_part('bash_big_result_share')} of Bash result tokens come from'
          ' results over 2k'
          ' (${fixedWithCommas(_of('bash_tokens_per_day'))} tokens/day)',
      action:
          "read files with ranges (sed -n 'a,bp', grep -n), never cat a "
          'whole file; cap every pipeline stage, not just the last',
      perDay: null,
    );
  }

  Lever? get _prefix {
    final before = doubleOf(_before?['standing_tokens_est']) ?? 0;
    final now = _of('standing_tokens_est');
    if (before == 0 || (now - before) / before <= _prefixGrowth) return null;
    return (
      category: 'standing prefix',
      title: 'Always-loaded context grew',
      evidence:
          '${fixedWithCommas(before)} -> ${fixedWithCommas(now)}'
          ' est tokens per call',
      action:
          'compact the surfaces that grew (see checkup); archive finished'
          ' memory entries',
      perDay: null,
    );
  }

  Lever? get _images {
    if (_of('image_usd_share') <= _imageShare) return null;
    return (
      category: 'agent mechanics',
      title: 'Images held in context',
      evidence: '${_part('image_usd_share')} of spend',
      action: 'extend the shrink hook to the tools returning screenshots',
      perDay: null,
    );
  }
}

Lever? _unused(List<String> servers, List<String> skills) {
  if (servers.isEmpty && skills.isEmpty) return null;
  String list(List<String> names) => names.isEmpty ? '-' : names.join(', ');
  return (
    category: 'standing prefix',
    title: 'Unused MCP servers / skills',
    evidence: 'MCP: ${list(servers)}; skills: ${list(skills)}',
    action: 'park them (mcp_park.sh / move skill dir to backups/skills-parked)',
    perDay: null,
  );
}

/// Every lever whose rule holds for the [metrics], the largest saving first.
/// [before] has the numbers of the previous snapshot; [servers] and [skills]
/// are the ones that nobody uses.
List<Lever> leversFor(
  Json metrics,
  Json? before, {
  List<String> servers = const [],
  List<String> skills = const [],
}) {
  final rules = _Rules(metrics, before);
  return sortedBy([
    ?rules._subagents,
    ?rules._length,
    ?rules._home,
    ?rules._batching,
    ?rules._bash,
    ?rules._prefix,
    ?rules._images,
    ?_unused(servers, skills),
  ], (a, b) => (b.perDay ?? 0).compareTo(a.perDay ?? 0));
}

/// The [levers] as a table.
List<String> leverLines(List<Lever> levers) => levers.isEmpty
    ? const ['_No rule fired._']
    : tableOf(
        const ['category', 'lever', 'evidence', r'est $/day', 'action'],
        [
          for (final (:category, :title, :evidence, :action, :perDay) in levers)
            [
              ...[category, title, evidence],
              if (perDay == null || perDay == 0)
                '-'
              else
                '\$${fixedWithCommas(perDay, 2)}',
              action,
            ],
        ],
      );

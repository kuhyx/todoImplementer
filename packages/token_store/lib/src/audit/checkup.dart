/// What each call still pays for, whether it is used or not.
/// Python: `tokens/audit/checkup.py`.
library;

import 'package:python_compat/python_compat.dart';
import 'package:token_store/src/audit/model.dart';
import 'package:token_store/src/audit/surfaces.dart';
import 'package:token_store/src/audit/table.dart';
import 'package:token_store/src/audit/unused.dart';
import 'package:token_store/src/numbers.dart';

List<String> _usage(List<Usage> rows) => tableOf(
  const ['name', '${kShortDays}d', '${kLongDays}d', 'verdict'],
  [
    for (final row in rows)
      [
        ...[row.name, '${row.short}', '${row.long}'],
        if (isDead(row)) '**park**' else 'keep',
      ],
  ],
);

/// The [surfaces] over [turns] calls that weighed [total] tokens, and the calls
/// in [usage].
List<String> checkupLines(
  List<Surface> surfaces,
  UsageTable usage, {
  required int turns,
  required int total,
}) {
  final weight = kWeights['cache_read_input_tokens']!;
  double share(int tokens) =>
      total <= 0 ? 0 : tokens * turns * weight / total * 100;
  return [
    ...['# Standing-cost checkup', ''],
    [
      'Every row below is billed on each of ${commasIn('$turns')} turns.',
      'Shares are weighted (cache-read weight 0.1).',
    ].join(' '),
    ...['', '## Surfaces'],
    ...tableOf(
      const ['surface', 'est tokens', 'share', 'detail'],
      [
        for (final (:name, :detail, :tokens) in surfaces)
          [
            name,
            if (tokens == 0) 'A/B only' else commasIn('$tokens'),
            '${pythonFixed(share(tokens), 2)}%',
            detail,
          ],
      ],
    ),
    ...['', '## MCP servers', '', ..._usage(usage.servers)],
    ...['', '## Skills', '', ..._usage(usage.skills)],
    ...['', '_A surface marked `A/B only` cannot be sized from disk._', ''],
  ];
}

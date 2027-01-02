/// The family that a model is shown as: Haiku, Opus, Sonnet or Free.
/// Python: `tokens_api/model_group.py`.
library;

import 'dart:convert';

import 'package:sqlite3/sqlite3.dart';
import 'package:token_store/src/record.dart';

const String _free = 'Free';
const Map<String, String> _families = {
  'haiku': 'Haiku',
  'opus': 'Opus',
  'sonnet': 'Sonnet',
};
final List<String> _order = [_free, ..._families.values];

/// The family of [model]; one that is not a model stays as it is.
String groupOf(String model) {
  const maker = 'anthropic/';
  final name = model.startsWith(maker) ? model.substring(maker.length) : model;
  if (model.startsWith('<') || name.isEmpty) return model;
  if (name.endsWith(':free') || !name.startsWith('claude-')) return _free;
  return _families.entries
          .where((family) => name.contains(family.key))
          .firstOrNull
          ?.value ??
      model;
}

/// The dollars of each family, from the JSON object [models] of the store.
Map<String, double> regroup(String? models) {
  final out = <String, double>{};
  for (final MapEntry(:key, :value) in _read(models).entries) {
    final group = groupOf(key);
    out[group] = (out[group] ?? 0) + (value! as num);
  }
  return out;
}

Json _read(String? models) =>
    models == null || models.isEmpty ? const {} : jsonDecode(models) as Json;

/// Where a family stands in a list; those without a place come last.
int groupRank(String group) {
  final at = _order.indexOf(group);
  return at < 0 ? _order.length : at;
}

/// Gives [db] the functions that the statements use.
void addGroupFunctions(Database db) {
  db
    ..createFunction(
      functionName: 'model_group',
      argumentCount: const AllowedArgumentCount(1),
      deterministic: true,
      function: (found) => groupOf(found[0]! as String),
    )
    ..createFunction(
      functionName: 'has_model_group',
      argumentCount: const AllowedArgumentCount(2),
      deterministic: true,
      function: (found) =>
          _read(found[0] as String?).keys.any((id) => groupOf(id) == found[1])
          ? 1
          : 0,
    );
}

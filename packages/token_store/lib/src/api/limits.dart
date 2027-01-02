/// How long a file may be that is in the context of each call. Python:
/// `tokens_api/limits.py`; the numbers are in its `context_limits.json`.
library;

import 'package:token_store/src/record.dart';

/// What a file is, and how long.
typedef FileSize = ({
  String name,
  String kind,
  String standing,

  /// By the names of [_measures].
  Map<String, int> sizes,
});

const Map<String, String> _measures = {
  'lines': 'lines',
  'bytes': 'bytes',
  'standing_bytes': 'standing bytes',
  'tokens': 'tokens',
};

/// [value] with a comma after each thousand.
String withCommas(num value) => '$value'.replaceAllMapped(
  RegExp(r'(?<!\.\d*)\d(?=(\d{3})+(?!\d))'),
  (digit) => '${digit[0]},',
);

List<Json> _rulesFor(Json config, String name, FileSize file) => [
  for (final rule in (config[name]! as List<Object?>).cast<Json>())
    if ((rule['name'] ?? file.name) == file.name &&
        file.kind.contains('${rule['kind'] ?? ''}') &&
        (rule['standing'] ?? file.standing) == file.standing)
      rule,
];

List<Json> _breaches(List<Json> rules, FileSize file, {required bool isHard}) =>
    [
      for (final rule in rules)
        for (final MapEntry(:key, value: label) in _measures.entries)
          if (rule[key] case final num limit when file.sizes[key]! > limit)
            {
              'measure': label,
              'value': file.sizes[key],
              'limit': limit,
              'why': rule['why'],
              'hard': isHard,
            },
    ];

List<String> _texts(List<Json> rules) => [
  for (final rule in rules)
    for (final MapEntry(:key, value: label) in _measures.entries)
      if (rule[key] case final num limit) '${withCommas(limit)} $label',
];

/// What [config] says about [file].
Json limitStatus(Json config, FileSize file) {
  final hard = _rulesFor(config, 'hard', file);
  final soft = _rulesFor(config, 'budgets', file);
  final over = _breaches(hard, file, isHard: true);
  final breaches = [...over, ..._breaches(soft, file, isHard: false)];
  return {
    'status': over.isNotEmpty
        ? 'over hard limit'
        : breaches.isNotEmpty
        ? 'over budget'
        : 'ok',
    'breaches': breaches,
    'hard_limits': _texts(hard),
    'budgets': _texts(soft),
  };
}

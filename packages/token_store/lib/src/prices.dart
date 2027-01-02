/// List prices in US dollars for each model; the table is `prices.json`.
///
/// A subscription is not billed by them, but they are the best measure of how
/// fast a usage limit drains.
library;

import 'dart:convert';
import 'dart:io';

/// Prices are for this many tokens.
const int kPerMillion = 1000000;

/// What a cache write for 5 minutes costs, as a multiple of plain input.
const double kWrite5m = 1.25;

/// What a cache write for an hour costs, as a multiple of plain input.
const double kWrite1h = 2;

/// Where a usage keeps the cache writes for an hour.
const String kCache1h = 'cache_creation_1h';

/// Where a usage keeps the cache writes for 5 minutes.
const String kCache5m = 'cache_creation_5m';

/// The list prices of one model, in dollars for a million tokens.
typedef Price = ({double input, double output, double cacheRead});

typedef _Version = ({String family, int major, int minor});

/// The price of every known model.
class PriceBook {
  /// The [models], and the id of the one that stands for an unknown one.
  new(this.models, this.fallback);

  /// Reads a `prices.json`.
  factory load(String path) {
    final data =
        jsonDecode(File(path).readAsStringSync()) as Map<String, Object?>;
    double of(Object? row, String field) =>
        ((row! as Map<String, Object?>)[field]! as num).toDouble();
    return PriceBook({
      for (final MapEntry(:key, :value)
          in (data['models']! as Map<String, Object?>).entries)
        key: (
          input: of(value, 'input'),
          output: of(value, 'output'),
          cacheRead: of(value, 'cache_read'),
        ),
    }, data['default']! as String);
  }

  /// The prices by model id.
  final Map<String, Price> models;

  /// The id whose prices an unknown model gets.
  final String fallback;

  final Map<String, Price> _found = {};

  /// The exact id, else the newest listed version of its family at or below
  /// it, else the longest prefix, else the [fallback].
  ///
  /// A model newer than the table costs what the last listed one of its family
  /// costs, not what the shorter id costs that it starts with.
  Price forModel(String model) => _found[model] ??= _find(model);

  Price _find(String model) {
    final exact = models[model] ?? models[_kin(model)];
    if (exact != null) return exact;
    final prefixes = models.keys.where(model.startsWith);
    if (prefixes.isEmpty) return models[fallback]!;
    return models[prefixes.reduce((a, b) => b.length > a.length ? b : a)]!;
  }

  static final RegExp _id = RegExp(
    r'^(claude-[a-z]+)-([0-9]+)-([0-9]{1,2})(?:-[0-9]{8})?$',
  );

  static _Version? _version(String model) {
    final match = _id.firstMatch(model);
    if (match == null) return null;
    return (
      family: match[1]!,
      major: int.parse(match[2]!),
      minor: int.parse(match[3]!),
    );
  }

  static int _compare(_Version a, _Version b) =>
      a.major != b.major ? a.major - b.major : a.minor - b.minor;

  String? _kin(String model) {
    final want = _version(model);
    if (want == null) return null;
    (_Version, String)? best;
    for (final id in models.keys) {
      final version = _version(id);
      if (version == null || version.family != want.family) continue;
      if (_compare(version, want) > 0) continue;
      final order = best == null ? 1 : _compare(version, best.$1);
      // Of two ids with one version, the later in the alphabet.
      if (order > 0 || (order == 0 && id.compareTo(best!.$2) > 0)) {
        best = (version, id);
      }
    }
    return best?.$2;
  }

  /// What one call with this [usage] costs at list price, in dollars.
  ///
  /// With no split between 1 hour and 5 minutes the whole cache write has the
  /// price of 5 minutes: too low perhaps, never too high.
  double priceOf(String model, Map<String, int> usage) {
    final price = forModel(model);
    final creation = usage['cache_creation_input_tokens'] ?? 0;
    final oneHour = usage[kCache1h] ?? 0;
    final fiveMinutes = usage[kCache5m] ?? creation - oneHour;
    return ((usage['input_tokens'] ?? 0) * price.input +
            fiveMinutes * kWrite5m * price.input +
            oneHour * kWrite1h * price.input +
            (usage['cache_read_input_tokens'] ?? 0) * price.cacheRead +
            (usage['output_tokens'] ?? 0) * price.output) /
        kPerMillion;
  }
}

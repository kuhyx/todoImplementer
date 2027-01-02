/// Numbers and orders as Python makes them.
library;

import 'package:python_compat/python_compat.dart';

/// `sum(values)` of floats: Python keeps what each step rounds away.
double pythonSum(Iterable<double> values) {
  var total = 0.0;
  var lost = 0.0;
  for (final value in values) {
    final next = total + value;
    lost += total.abs() >= value.abs()
        ? (total - next) + value
        : (value - next) + total;
    total = next;
  }
  return lost != 0 && lost.isFinite ? total + lost : total;
}

/// `round(value)`: a half goes to the even neighbour.
int roundHalfEven(double value) {
  final below = value.floorToDouble();
  final rest = value - below;
  final up = rest > 0.5 || (rest == 0.5 && below % 2 != 0);
  return below.toInt() + (up ? 1 : 0);
}

/// `int(float(str(value)))`; 0 for what is no number.
int wholeOf(Object? value) {
  final number = pythonFloatOf(value);
  return number == null || !number.isFinite ? 0 : number.truncate();
}

/// [value] when it is a number, as a double.
double? doubleOf(Object? value) => value is num ? value.toDouble() : null;

/// The local day of [stamp], as `2027-01-02`.
String dayOf(double stamp) => '${dayOfSeconds(stamp) ?? ''}';

/// `sorted(items, key=...)`: equal ones keep their order.
List<T> sortedBy<T>(Iterable<T> items, Comparator<T> compare) {
  final list = items.toList();
  final order = [for (var at = 0; at < list.length; at++) at]
    ..sort((a, b) {
      final found = compare(list[a], list[b]);
      return found != 0 ? found : a - b;
    });
  return [for (final at in order) list[at]];
}

/// The first of [items] with the smallest number.
T minBy<T>(Iterable<T> items, double Function(T item) of) =>
    items.reduce((best, next) => of(next) < of(best) ? next : best);

/// `round(value, places)`.
double roundTo(double value, int places) =>
    double.parse(pythonFixed(value, places));

/// `f"{number:,}"` of the digits in [number].
String commasIn(String number) => number.replaceAllMapped(
  RegExp(r'(?<!\.\d*)\d(?=(\d{3})+(?!\d))'),
  (digit) => '${digit[0]},',
);

/// `f"{value:,.Nf}"` with [places] digits after the point.
String fixedWithCommas(double value, [int places = 0]) =>
    commasIn(pythonFixed(value, places));

/// `f"{part:.N%}"` of a [part] of one.
String percentOf(double part, [int places = 0]) =>
    '${pythonFixed(part * 100, places)}%';

/// A count by name, as Python's `Counter`.
extension Counting on Map<String, int> {
  /// Adds [count] to what [key] has.
  void count(String key, [int count = 1]) =>
      this[key] = (this[key] ?? 0) + count;

  /// The entries by their count, the largest first; equal ones in the order in
  /// which they came. Only [top] of them when that is given.
  List<MapEntry<String, int>> ranked([int? top]) {
    final all = sortedBy(entries, (a, b) => b.value.compareTo(a.value));
    return top == null ? all : all.take(top).toList();
  }
}

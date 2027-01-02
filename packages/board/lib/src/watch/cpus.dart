/// Sets of CPUs, and the threads that may run on them.
library;

import 'dart:ffi';

const int _bytes = 128; // The size of `cpu_set_t`.
const int _most = 63;
final RegExp _digits = RegExp(r'^[0-9]+$');

@Native<Pointer<Void> Function(Size, Size)>(symbol: 'calloc')
external Pointer<Void> _calloc(int count, int size);

@Native<Void Function(Pointer<Void>)>(symbol: 'free')
external void _free(Pointer<Void> memory);

@Native<Int Function(Int, Size, Pointer<Uint64>)>(symbol: 'sched_getaffinity')
external int _getAffinity(int thread, int size, Pointer<Uint64> mask);

@Native<Int Function(Int, Size, Pointer<Uint64>)>(symbol: 'sched_setaffinity')
external int _setAffinity(int thread, int size, Pointer<Uint64> mask);

/// A set of CPUs, one bit for each. No PC of kuhy has more than 63 threads.
extension type const Cpus(int bits) implements Object {
  /// The CPUs [numbers].
  factory of(Iterable<int> numbers) =>
      Cpus(numbers.where((n) => n < _most).fold(0, (all, n) => all | 1 << n));

  /// The CPUs of a list of the kernel, like `0-5,12-17`.
  factory parse(String text) => Cpus.of([
    for (final part in text.trim().split(','))
      if (part.split('-') case [final first, ...final rest]
          when _digits.hasMatch(first))
        for (
          var n = int.parse(first);
          n <= int.parse(rest.firstOrNull ?? first);
          n++
        )
          n,
  ]);

  /// No CPU.
  static const Cpus none = Cpus(0);

  /// Whether it has none.
  bool get isEmpty => bits == 0;

  /// Whether it has one.
  bool get isNotEmpty => bits != 0;

  /// Its lowest CPU.
  int get first => (bits & -bits).bitLength - 1;

  /// How many it has.
  int get count => numbers.length;

  /// Its CPUs, the lowest first.
  Iterable<int> get numbers sync* {
    for (var n = 0; n < _most; n++) {
      if (bits & 1 << n != 0) yield n;
    }
  }

  /// The CPUs in both.
  Cpus operator &(Cpus other) => Cpus(bits & other.bits);

  /// The CPUs in any of both.
  Cpus operator |(Cpus other) => Cpus(bits | other.bits);
}

T _withMask<T>(T Function(Pointer<Uint64> mask) work) {
  final mask = _calloc(1, _bytes).cast<Uint64>();
  try {
    return work(mask);
  } finally {
    _free(mask.cast());
  }
}

/// Where [thread] may run; null when it is gone.
Cpus? affinityOf(int thread) => _withMask(
  (mask) => _getAffinity(thread, _bytes, mask) == 0 ? Cpus(mask.value) : null,
);

/// Lets [thread] run on [cpus] only. Nothing happens when it is gone, or when
/// a group took these CPUs away.
void setAffinityOf(int thread, Cpus cpus) => _withMask((mask) {
  mask.value = cpus.bits;
  _setAffinity(thread, _bytes, mask);
});

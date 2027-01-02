/// The `flock` of a file, as the Python programs and `flock(1)` take it.
library;

import 'dart:convert';
import 'dart:ffi';
import 'dart:io';

@Native<Pointer<Void> Function(Size)>(symbol: 'malloc')
external Pointer<Void> _malloc(int size);

@Native<Void Function(Pointer<Void>)>(symbol: 'free')
external void _free(Pointer<Void> memory);

@Native<Int Function(Pointer<Uint8>, Int, VarArgs<(UnsignedInt,)>)>(
  symbol: 'open',
)
external int _open(Pointer<Uint8> path, int flags, int mode);

@Native<Int Function(Int, Int)>(symbol: 'flock')
external int _flock(int file, int operation);

@Native<Int Function(Int)>(symbol: 'close')
external int _close(int file);

const int _readWrite = 0x2;
const int _create = 0x40;
const int _private = 0x80000; // O_CLOEXEC

/// How long a waiter sleeps between two tries.
const Duration kPoll = Duration(milliseconds: 50);

/// An open file that can hold a lock. Two of them on one file exclude each
/// other, also in one process.
class Flock {
  /// Opens [path], and makes it when [create] is set.
  ///
  /// Throws a [FileSystemException] when that is not possible.
  factory(String path, {bool create = false}) {
    final bytes = utf8.encode(path);
    final text = _malloc(bytes.length + 1).cast<Uint8>();
    text.asTypedList(bytes.length + 1)
      ..setAll(0, bytes)
      ..last = 0;
    const mode = 0x1a4; // rw-r--r--
    final flags = _readWrite | _private | (create ? _create : 0);
    final file = _open(text, flags, mode);
    _free(text.cast());
    if (file < 0) throw FileSystemException('cannot open', path);
    return Flock._(path, file);
  }
  new _(this.path, this._file);

  /// The file [path]; null when it is gone.
  static Flock? of(String path) {
    try {
      return Flock(path);
    } on FileSystemException {
      return null;
    }
  }

  /// The name it was opened with.
  final String path;

  final int _file;
  bool _isOpen = true;

  /// Whether [name] still leads to this file, and not to a newer one.
  bool isAt(String name) {
    try {
      final now = Link('/proc/self/fd/$_file').targetSync();
      return now == File(name).resolveSymbolicLinksSync();
    } on FileSystemException {
      return false;
    }
  }

  /// Takes the lock when nobody else has it.
  bool tryLock() => _flock(_file, 0x2 | 0x4) == 0;

  /// Takes the lock, and waits for it at most [limit]. Without a limit it
  /// waits until it has the lock.
  Future<bool> lock([Duration? limit]) async {
    final clock = Stopwatch()..start();
    while (!tryLock()) {
      if (limit != null && clock.elapsed >= limit) return false;
      await Future<void>.delayed(kPoll);
    }
    return true;
  }

  /// Gives the lock back.
  void unlock() => _flock(_file, 0x8);

  /// Closes the file, which gives the lock back too.
  void close() {
    if (_isOpen) _close(_file);
    _isOpen = false;
  }
}

/// Runs [work] while it holds the lock of [path].
Future<T> withFlock<T>(String path, Future<T> Function() work) async {
  final file = Flock(path, create: true);
  try {
    await file.lock();
    return await work();
  } finally {
    file.close();
  }
}

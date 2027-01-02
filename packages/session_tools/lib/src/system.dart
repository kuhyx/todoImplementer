/// The calls of the system that `dart:io` does not have.
library;

import 'dart:convert';
import 'dart:ffi';

@Native<Pointer<Void> Function(Size)>(symbol: 'malloc')
external Pointer<Void> _malloc(int size);

@Native<Int Function(Pointer<Uint8>, Int, VarArgs<(UnsignedInt,)>)>(
  symbol: 'open',
)
external int _open(Pointer<Uint8> path, int flags, int mode);

@Native<Int Function(Int, Int)>(symbol: 'flock')
external int _flock(int file, int operation);

@Native<Int Function(Int)>(symbol: 'close')
external int _close(int file);

@Native<Int Function(Pointer<Uint8>, Pointer<Uint8>, Int)>(symbol: 'setenv')
external int _setenv(Pointer<Uint8> name, Pointer<Uint8> value, int overwrite);

@Native<Pointer<Void> Function(Int, Pointer<Void>)>(symbol: 'signal')
external Pointer<Void> _signal(int signal, Pointer<Void> handler);

@Native<Int Function(Int, Pointer<Uint8>, Pointer<Void>)>(
  symbol: 'pthread_sigmask',
)
external int _sigmask(int how, Pointer<Uint8> set, Pointer<Void> old);

@Native<Int Function(Pointer<Uint8>, Pointer<Pointer<Uint8>>)>(symbol: 'execv')
external int _execv(Pointer<Uint8> path, Pointer<Pointer<Uint8>> words);

@Native<Int Function(Int, Int, VarArgs<(Int,)>)>(symbol: 'fcntl')
external int _fcntl(int file, int command, int value);

@Native<Int Function(Pointer<Int32>, Int)>(symbol: 'pipe2')
external int _pipe(Pointer<Int32> ends, int flags);

@Native<
  Int Function(
    Pointer<Uint8>,
    Pointer<Uint8>,
    Pointer<Uint8>,
    UnsignedLong,
    Pointer<Void>,
  )
>(symbol: 'mount')
external int _mount(
  Pointer<Uint8> source,
  Pointer<Uint8> target,
  Pointer<Uint8> kind,
  int flags,
  Pointer<Void> data,
);

/// The number of the user.
@Native<UnsignedInt Function()>(symbol: 'getuid')
external int getuid();

/// The number of the group of the user.
@Native<UnsignedInt Function()>(symbol: 'getgid')
external int getgid();

// Nothing is given back: the program becomes another one soon.
Pointer<Uint8> _text(List<int> bytes) {
  final text = _malloc(bytes.length + 1).cast<Uint8>();
  text.asTypedList(bytes.length + 1)
    ..setAll(0, bytes)
    ..last = 0;
  return text;
}

/// Takes the flock of [path] and returns its file; null when it is taken.
///
/// The program that this one becomes still holds it.
int? takeLock(String path) {
  // O_RDWR, O_CREAT
  final file = _open(_text(utf8.encode(path)), 0x2 | 0x40, 0x1a4);
  if (file < 0) return null;
  // LOCK_EX, LOCK_NB
  if (_flock(file, 0x2 | 0x4) == 0) return file;
  _close(file);
  return null;
}

/// Gives back what [takeLock] took.
void giveLock(int file) => _close(file);

/// Keeps [file] from the programs that this one starts.
void keepPrivate(int file) => _fcntl(file, 2, 1); // F_SETFD, FD_CLOEXEC

/// Opens a pipe. Only the end `into` goes on to the programs that this one
/// starts.
({int from, int into}) openPipe() {
  final ends = _malloc(2 * sizeOf<Int32>()).cast<Int32>();
  if (_pipe(ends, 0) != 0) throw StateError('no pipe');
  keepPrivate(ends[0]);
  return (from: ends[0], into: ends[1]);
}

/// Closes an end of [openPipe].
void closeEnd(int file) => _close(file);

/// Shows the folder or file [source] at [target] too; with [deep] also what is
/// mounted below it.
void bind(String source, String target, {bool deep = false}) =>
    _show(source, target, null, 0x1000 | (deep ? 0x4000 : 0));

/// Puts an empty folder in RAM over [target].
void mountEmpty(String target) => _show('tmpfs', target, 'tmpfs', 0);

void _show(String source, String target, String? kind, int flags) {
  final [from, to] = [
    source,
    target,
  ].map((w) => _text(utf8.encode(w))).toList();
  final type = kind == null ? nullptr.cast<Uint8>() : _text(utf8.encode(kind));
  if (_mount(from, to, type, flags, nullptr) != 0) {
    throw StateError('mount: $source does not go to $target');
  }
}

/// Becomes the program [path] with the [words] after its name. Returns only
/// when that is not possible. Other programs see it as [name].
void become(
  String path,
  List<String> words, {
  Map<String, String> environment = const {},
  String? name,
}) {
  for (final MapEntry(:key, :value) in environment.entries) {
    _setenv(_text(utf8.encode(key)), _text(utf8.encode(value)), 1);
  }
  // Dart ignores SIGPIPE, and the next program would too: `find / | head`
  // has to end with `head`.
  _signal(13, nullptr);
  final none = _text(List.filled(128, 0));
  _sigmask(2, none, nullptr);
  final all = [name ?? path.split('/').last, ...words];
  final list = _malloc((all.length + 1) * sizeOf<Pointer<Uint8>>())
      .cast<Pointer<Uint8>>();
  for (final (at, word) in all.indexed) {
    list[at] = _text(utf8.encode(word));
  }
  list[all.length] = nullptr;
  _execv(_text(utf8.encode(path)), list);
}

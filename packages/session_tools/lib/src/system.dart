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

/// The number of the user.
@Native<UnsignedInt Function()>(symbol: 'getuid')
external int getuid();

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

/// Becomes the program [path] with the [words] after its name. Returns only
/// when that is not possible.
void become(
  String path,
  List<String> words, {
  Map<String, String> environment = const {},
}) {
  for (final MapEntry(:key, :value) in environment.entries) {
    _setenv(_text(utf8.encode(key)), _text(utf8.encode(value)), 1);
  }
  // Dart ignores SIGPIPE, and the next program would too: `find / | head`
  // has to end with `head`.
  _signal(13, nullptr);
  final none = _text(List.filled(128, 0));
  _sigmask(2, none, nullptr);
  final all = [path.split('/').last, ...words];
  final list = _malloc((all.length + 1) * sizeOf<Pointer<Uint8>>())
      .cast<Pointer<Uint8>>();
  for (final (at, word) in all.indexed) {
    list[at] = _text(utf8.encode(word));
  }
  list[all.length] = nullptr;
  _execv(_text(utf8.encode(path)), list);
}

/// Writes that a power cut cannot tear, and reads that never throw.
library;

import 'dart:convert';
import 'dart:ffi';
import 'dart:io';

import 'package:python_compat/python_compat.dart';

@Native<Pointer<Void> Function(Size)>(symbol: 'malloc')
external Pointer<Void> _malloc(int size);

@Native<Void Function(Pointer<Void>)>(symbol: 'free')
external void _free(Pointer<Void> memory);

@Native<Int Function(Pointer<Uint8>, Int, VarArgs<(UnsignedInt,)>)>(
  symbol: 'open',
)
external int _open(Pointer<Uint8> path, int flags, int mode);

@Native<Int Function(Int)>(symbol: 'fsync')
external int _fsync(int file);

@Native<Int Function(Int, Int)>(symbol: 'flock')
external int _flock(int file, int operation);

@Native<Int Function(Int)>(symbol: 'close')
external int _close(int file);

const int _create = 0x40;
const int _private = 0x80000; // O_CLOEXEC

int _opened(String path, int flags) {
  final bytes = utf8.encode(path);
  final text = _malloc(bytes.length + 1).cast<Uint8>();
  text.asTypedList(bytes.length + 1)
    ..setAll(0, bytes)
    ..last = 0;
  final file = _open(text, flags | _private, 0x1a4);
  _free(text.cast());
  if (file < 0) throw FileSystemException('cannot open', path);
  return file;
}

/// Makes a rename in [folder] survive a power cut.
void syncFolder(String folder) {
  final file = _opened(folder, 0);
  _fsync(file);
  _close(file);
}

/// Runs [work] while it holds the `flock` of [path], as `fcntl.flock` does.
T locked<T>(String path, T Function() work) {
  final file = _opened(path, 0x2 | _create);
  try {
    while (_flock(file, 0x2) != 0) {}
    return work();
  } finally {
    _close(file);
  }
}

/// Replaces [path] with [text]: a reader sees the old file or the new one.
///
/// [durable] false leaves out the two syncs, for a file that can be rebuilt.
void writeText(String path, String text, {bool durable = true}) {
  final file = File(path);
  final folder = file.parent..createSync(recursive: true);
  final name = path.substring(path.lastIndexOf('/') + 1);
  final part = File('${folder.path}/.$name.$pid.0.tmp');
  try {
    part
      ..writeAsStringSync(text, flush: durable)
      ..renameSync(path);
  } on Object {
    if (part.existsSync()) part.deleteSync();
    rethrow;
  }
  if (durable) syncFolder(folder.path);
}

/// Adds one line to [path] and waits until the disk has it.
void appendLine(String path, String line) {
  final file = File(path);
  file.parent.createSync(recursive: true);
  file.writeAsStringSync(
    '${line.replaceFirst(RegExp(r'\n+$'), '')}\n',
    mode: FileMode.append,
    flush: true,
  );
}

/// Writes [data] as the board's run files are written.
void writeJson(String path, Object? data, {bool durable = true}) => writeText(
  path,
  '${pythonJsonEncode(data, indent: 2, sortKeys: true)}\n',
  durable: durable,
);

/// The JSON in [path]; null when it is not there or cannot be read.
Object? readJson(String path) {
  try {
    return pythonJsonDecodeBytes(File(path).readAsBytesSync());
  } on FileSystemException {
    return null;
  } on FormatException {
    return null;
  }
}

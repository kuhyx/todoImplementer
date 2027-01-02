/// The disk that the builds use. Python: `runner/diskshare.py`.
library;

import 'dart:io';

import 'package:board/src/places.dart';
import 'package:board/src/watch/pc.dart';

const double _hot = 70; // Degrees: from here on it slows itself down.
const double _cool = 69; // With nothing to do it has 67 to 69.
final RegExp _octal = RegExp(r'\\([0-7]{3})');

/// The number, like `259:0`, of the whole disk that holds [path]; null when it
/// is on no single disk.
String? diskOf(Pc pc, String path) {
  final String real;
  try {
    real = Directory(path).resolveSymbolicLinksSync();
  } on FileSystemException {
    return null;
  }
  String? device;
  var longest = -1;
  for (final line in pc.read('${pc.proc}/self/mountinfo').split('\n')) {
    final words = line.split(' ');
    if (words.length < 5) continue;
    final top = words[4].replaceAllMapped(
      _octal,
      (code) => String.fromCharCode(int.parse(code[1]!, radix: 8)),
    );
    // The last one of two at one place is on top.
    if (top.length < longest || !(top == '/' || isIn(real, top))) continue;
    longest = top.length;
    device = words[2];
  }
  if (device == null) return null;
  final String folder;
  try {
    folder = Directory('${pc.blocks}/$device').resolveSymbolicLinksSync();
  } on FileSystemException {
    return null;
  }
  final isPart = File('$folder/partition').existsSync();
  final number = pc.read('${isPart ? folderOf(folder) : folder}/dev').trim();
  return number.isEmpty ? null : number;
}

/// Says whether the disk is so hot that it slows itself down. One that names
/// no temperature is never hot.
class Heat {
  /// Looks for the sensor of [disk], a number like `259:0`.
  new(this.pc, String? disk) {
    if (disk == null) return;
    final String drive;
    try {
      // The drive is above its one disk.
      drive = folderOf(
        Directory('${pc.blocks}/$disk').resolveSymbolicLinksSync(),
      );
    } on FileSystemException {
      return;
    }
    final names = pc.namesIn(drive).where((n) => n.startsWith('hwmon')).toList()
      ..sort();
    for (final name in names) {
      final file = '$drive/$name/temp1_input';
      if (!File(file).existsSync()) continue;
      _sensor = file;
      return;
    }
  }

  /// The PC.
  final Pc pc;

  String? _sensor;
  bool _isHot = false;

  /// Reads the sensor.
  bool look() {
    final sensor = _sensor;
    if (sensor == null) return false;
    // A drive that does not answer is no reason to hold anything back.
    final degrees = (int.tryParse(pc.read(sensor).trim()) ?? 0) / 1000;
    return _isHot = degrees >= (_isHot ? _cool : _hot);
  }
}

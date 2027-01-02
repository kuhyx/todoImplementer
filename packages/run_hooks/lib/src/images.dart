/// A session reads a small copy of a large image.
/// Python: `runner/hooks/shrink_read.py`.
library;

import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:crypto/crypto.dart';
import 'package:run_hooks/src/hook.dart';

const int _maxEdge = 1000;
const List<String> _endings = ['.png', '.jpg', '.jpeg', '.webp'];
const Duration _limit = Duration(seconds: 20);
const int _keyLength = 20;

String _folder(Map<String, String> environment) {
  String? named(String name) => switch (environment[name]) {
    null || '' => null,
    final value => value,
  };
  final board =
      named('TODOIMPL_HOME') ?? '${named('HOME') ?? ''}/.cache/todoImplementer';
  return named('TODOIMPL_SHRINK_DIR') ?? '$board/shrink';
}

/// What `magick` prints; an error when it fails or takes too long.
Future<String> _magick(List<String> arguments) async {
  final process = await Process.start('magick', arguments);
  final said = process.stdout.transform(utf8.decoder).join();
  final errors = process.stderr.drain<void>();
  final code = await process.exitCode.timeout(
    _limit,
    onTimeout: () {
      process.kill(ProcessSignal.sigkill);
      return -1;
    },
  );
  await errors;
  if (code != 0) throw ProcessException('magick', arguments, '', code);
  return await said;
}

/// The small copy of the image at [path]; null when there is no need for one.
Future<String?> _copyOf(String path, Map<String, String> environment) async {
  final ending = _endings.where(path.toLowerCase().endsWith).firstOrNull;
  final source = File(path);
  if (ending == null || !source.existsSync()) return null;
  final stat = source.statSync();
  final mark = [
    source.resolveSymbolicLinksSync(),
    stat.modified.microsecondsSinceEpoch,
    stat.size,
  ].join('\x00');
  final key = '${sha1.convert(utf8.encode(mark))}'.substring(0, _keyLength);
  final copy = File('${_folder(environment)}/$key$ending');
  if (copy.existsSync()) return copy.path;
  final size = await _magick(['identify', '-format', '%w %h', '$path[0]']);
  if (size.trim().split(' ').map(int.parse).reduce(max) <= _maxEdge) {
    return null;
  }
  copy.parent.createSync(recursive: true);
  final part = File('${_folder(environment)}/.$key-$pid$ending');
  try {
    const edge = '${_maxEdge}x$_maxEdge>';
    await _magick(['$path[0]', '-resize', edge, part.path]);
    part.renameSync(copy.path);
  } finally {
    if (part.existsSync()) part.deleteSync();
  }
  return copy.path;
}

/// Sends the read of a large image to its small copy.
Future<Json?> readVerdict(Json data, Map<String, String> environment) async {
  final input = data['tool_input']! as Json;
  final copy = await _copyOf('${input['file_path']}', environment);
  if (copy == null) return null;
  return {
    'hookSpecificOutput': {
      'hookEventName': 'PreToolUse',
      'updatedInput': {...input, 'file_path': copy},
    },
  };
}

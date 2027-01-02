/// What the session of a card does, for the board (`term.json` of its run).
/// Python: `term/hooks/ti_status.py`, which says why each rule is there.
library;

import 'dart:io';
import 'dart:math';

import 'package:python_compat/python_compat.dart';
import 'package:run_hooks/src/hook.dart';
import 'package:run_hooks/src/processes.dart';

const String _file = 'term.json';
const String _environmentFile = 'term-env.sh';
// The name of the tmux server that the sessions of the cards run under.
const String _socket = 'todoimpl';
// A session this old without a transcript has lost it.
const double _startup = 30;
const int _messageLength = 4000;
const int _noteLength = 500;
final RegExp _done = pythonRegExp(
  r"^\W*yes\W+we(?:'re|\W+are)\W+done\W*$",
  ignoreCase: true,
);
final RegExp _unsafe = RegExp(r'[^\w@%+=:,./-]');

/// Whether the Claude in [above] is the one of the card.
///
/// Not one that a session of the card started; [tmux] is `$TMUX`.
bool isOwn(List<({int id, String name})> above, String? tmux) {
  if (above.where((one) => one.name == 'claude').length > 1) return false;
  if (tmux == null || tmux == '' || above.isEmpty) return true;
  final [socket, ...rest] = tmux.split(',');
  return socket.split('/').last == _socket &&
      above.any((one) => '${one.id}' == rest.firstOrNull);
}

/// Whether [event] is of another session than the one of the card.
bool _isStale(Json data, Json event, double now) {
  final session = event['session_id'];
  final current = data['session_id'];
  if (event['hook_event_name'] == 'SessionStart' ||
      !pythonTruthOf(session) ||
      !pythonTruthOf(current) ||
      session == current) {
    return false;
  }
  final started = data['started_at'] as num? ?? 0;
  return now - started <= _startup ||
      FileSystemEntity.isFileSync('${data['transcript']}') ||
      !FileSystemEntity.isFileSync('${event['transcript_path']}');
}

/// The type of each task that still runs; null when [event] does not say.
List<String>? _background(Json event) => switch (event['background_tasks']) {
  final List<Object?> tasks => [
    for (final task in tasks)
      if (task is Json) pythonStrOf(task['type']),
    for (final _ in event['session_crons'] as List<Object?>? ?? const [])
      'timer',
  ],
  _ => null,
};

String _text(Object? value) => pythonTruthOf(value) ? pythonStrOf(value) : '';

String _first(String text, int count) =>
    String.fromCharCodes(text.runes.take(count));

String _last(String text, int count) {
  final all = text.runes.toList();
  return String.fromCharCodes(all.skip(max(0, all.length - count)));
}

/// Folds one [event] of a hook into [data].
void foldEvent(Json data, Json event, double now) {
  if (_isStale(data, event, now)) return;
  switch (event['hook_event_name']) {
    case 'SessionStart':
      data
        ..addAll({
          'session_id': event['session_id'],
          'transcript': event['transcript_path'],
          'source': event['source'],
          'started_at': now,
          'cwd': event['cwd'],
        })
        ..remove('ended_at')
        ..remove('background');
    case 'UserPromptSubmit':
      data
        ..['prompt_at'] = now
        ..remove('notification');
      final prompt = event['prompt'];
      if (prompt is String && _done.hasMatch(pythonStrip(prompt))) {
        data['done_word_at'] = now;
      } else {
        data.remove('done_word_at');
      }
    case 'Stop':
      final said = _text(event['last_assistant_message']);
      data['stop_at'] = now;
      data['last_message'] = _last(said, _messageLength);
      data['background'] = _background(event);
    case 'Notification':
      data['notification'] = {
        'type': event['notification_type'],
        'message': _first(_text(event['message']), _noteLength),
        'at': now,
      };
    case 'SessionEnd':
      data['ended_at'] = now;
      data['end_reason'] = event['reason'];
  }
  if (pythonTruthOf(event['session_id']) &&
      pythonTruthOf(event['transcript_path'])) {
    data['session_id'] = event['session_id'];
    data['transcript'] = event['transcript_path'];
  }
}

// Claude Code sources the file of CLAUDE_ENV_FILE before each shell command.
void _backfill(String run, Json event, Map<String, String> environment) {
  final target = environment['CLAUDE_ENV_FILE'] ?? '';
  final source = File('$run/$_environmentFile');
  if (event['hook_event_name'] != 'SessionStart' ||
      target == '' ||
      environment.containsKey('TODOIMPL_BUILD_CARD') ||
      !source.existsSync()) {
    return;
  }
  final name = _unsafe.hasMatch(source.path)
      ? "'${source.path.replaceAll("'", "'\"'\"'")}'"
      : source.path;
  File(target).writeAsStringSync('. $name\n', mode: FileMode.append);
}

Json _stored(File file) {
  try {
    final data = pythonJsonDecode(file.readAsStringSync());
    return data is Json ? data : {};
  } on FileSystemException {
    return {};
  } on FormatException {
    return {};
  }
}

/// Folds [event] into the file of the run that [environment] names.
void noteEvent(
  Json event,
  Map<String, String> environment, {
  Processes processes = const Processes(),
  DateTime? now,
}) {
  final run = environment['TODOIMPL_RUN_DIR'] ?? '';
  if (run == '' || !isOwn(processes.above, environment['TMUX'])) return;
  _backfill(run, event, environment);
  final file = File('$run/$_file');
  final data = _stored(file);
  final before = pythonJsonEncode(data);
  foldEvent(data, event, secondsOf(now ?? DateTime.now()));
  final after = pythonJsonEncode(data);
  // No write of the same: it could land over a start that came since the read.
  if (after == before) return;
  File('$run/.$_file.$pid')
    ..writeAsStringSync(after)
    ..renameSync(file.path);
}

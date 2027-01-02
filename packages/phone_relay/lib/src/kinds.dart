/// The kinds that the relay takes, each with the HTTP call it stands for.
///
/// The call goes to the board's own server, so a request of the phone passes
/// every check that a click passes. The table is the only way from a kind to
/// code: nothing is looked up by a name taken from the request.
library;

import 'dart:convert';

import 'package:phone_relay/src/tree_diff.dart';

/// Writes run one at a time, reads up to four at once.
enum Lane {
  /// Changes something.
  act,

  /// Only reads.
  read,
}

/// One HTTP request for the board: a GET, or a POST when it has a [body].
class Call {
  /// A GET of [target].
  const new read(this.target) : body = null;

  /// A POST of [body] to [target].
  const new act(this.target, this.body);

  /// The path with its query.
  final String target;

  /// What a POST sends.
  final Object? body;

  /// Which lane it runs in.
  Lane get lane => body == null ? .read : .act;
}

/// How a checked body becomes the call.
typedef CallOf = Call Function(Json body);

const _actions = [
  'start',
  'spec-answers',
  'spec-ok',
  'send',
  'ship',
  'cancel',
  'lesson-approve',
  'go',
  'rerun',
  'allow',
  'deny',
  'wont',
  'done-manually',
  'model',
  'effort',
  'priority',
  'done-when',
];
const _asks = [
  'answer',
  'take-recommended',
  'run',
  'undo',
  'approve',
  'reject',
];
const _sessions = [
  'resume',
  'mark',
  'delete',
  'handoff',
  'send',
  'new',
  'stop',
  'answer',
];

/// One segment of a path; nothing in it can end the path or start a query.
String _part(Object? text) =>
    Uri.encodeComponent('$text')
        .replaceAll('!', '%21')
        .replaceAll("'", '%27')
        .replaceAll('(', '%28')
        .replaceAll(')', '%29')
        .replaceAll('*', '%2A');

String _card(Json body) => '/api/task/${_part(body['card'])}';

String _words(String verb) => verb.replaceAll('-', '_');

CallOf _args(String path) =>
    (body) => Call.act(path, body['args']);

CallOf _onCard(String path) =>
    (body) => Call.act('${_card(body)}/$path', body['args']);

Call _transcript(Json body) {
  final page = ['before', 'after'].where(body.containsKey).firstOrNull;
  final query = page == null ? '' : '?$page=${body[page]}';
  return .read('/api/sessions/${_part(body['id'])}/transcript$query');
}

Call _tokens(Json body) {
  final query = body['query'] == '' ? '' : '?${body['query']}';
  return .read('/api/tokens${body['path']}$query');
}

/// The kinds that only read.
final Map<String, CallOf> readKinds = {
  'task_detail': (body) =>
      .read('${_card(body)}${body['diff'] == false ? '?diff=0' : ''}'),
  'task_issues': (body) => .read('${_card(body)}/issues'),
  'task_shot': (body) => .read('${_card(body)}/shot/${body['name']}'),
  'umbrella': (body) => .read('/api/umbrella/${_part(body['card'])}'),
  'umbrella_log': (body) =>
      .read('/api/umbrella/${_part(body['card'])}/log/${_part(body['log'])}'),
  'tokens': _tokens,
  'session_transcript': _transcript,
  'image_get': (body) =>
      .read('/api/image/${_part(body['folder'])}/${_part(body['file'])}'),
  'notes': (body) =>
      .read('/api/notes?since=${Uri.encodeQueryComponent('${body['since']}')}'),
};

/// The kinds of one card that change something.
final Map<String, CallOf> cardKinds = {
  for (final verb in _actions) 'task_${_words(verb)}': _onCard(verb),
  for (final verb in _asks) 'ask_${_words(verb)}': _onCard('ask/$verb'),
  'task_part_edit': _onCard('part-edit'),
};

/// Every kind that the board answers.
final Map<String, CallOf> routedKinds = {
  ...cardKinds,
  'new_task': _args('/api/new-task'),
  'note_set': _args('/api/notes/set'),
  'credits_fallback': _args('/api/settings/credits-fallback'),
  'run_override': _args('/api/settings/run-override'),
  for (final verb in ['merge', 'dismiss'])
    'merge_$verb': (body) =>
        .act('/api/merge/${_part(body['group'])}/$verb', body['args']),
  for (final verb in _sessions)
    'session_${_words(verb)}': _args('/api/sessions/$verb'),
  ...readKinds,
};

/// The lane of [kind]; what the worker answers itself is a read.
Lane laneOf(String kind) =>
    routedKinds.containsKey(kind) && !readKinds.containsKey(kind)
    ? .act
    : .read;

/// What a POST of [call] sends.
List<int> bytesOf(Call call) => utf8.encode(jsonEncode(call.body));

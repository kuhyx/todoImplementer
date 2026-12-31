/// Each relay kind as the HTTP route it stands for: the Dart half of the
/// server's table (`server/todoimpl/relay/kinds.py`). Both halves are held
/// to `contracts/relay-calls.json` by a test on each side.
library;

import 'package:flutter/foundation.dart';
import 'package:todo_implementer/model/json.dart';

/// One HTTP request: a GET, or a POST with a JSON [body].
@immutable
class HttpCall {
  /// A read.
  const new read(this.target) : method = 'GET', body = null;

  /// A write.
  const new write(this.target, this.body) : method = 'POST';

  /// `GET` or `POST`.
  final String method;

  /// Path and query on this origin.
  final String target;

  /// The JSON body of a POST.
  final Object? body;
}

const _askVerbs = {
  'answer',
  'take-recommended',
  'run',
  'undo',
  'approve',
  'reject',
};
const _sessionVerbs = {
  'resume',
  'mark',
  'delete',
  'handoff',
  'send',
  'new',
  'stop',
  'answer',
  'open',
};

String _seg(Json body, String key) => Uri.encodeComponent('${body[key] ?? ''}');

HttpCall? _read(String kind, Json b) => switch (kind) {
  'task_detail' => HttpCall.read(
    '/api/task/${_seg(b, 'card')}${b['diff'] == false ? '?diff=0' : ''}',
  ),
  'task_issues' => HttpCall.read('/api/task/${_seg(b, 'card')}/issues'),
  'task_shot' => HttpCall.read(
    '/api/task/${_seg(b, 'card')}/shot/${b['name']}',
  ),
  'umbrella' => HttpCall.read('/api/umbrella/${_seg(b, 'card')}'),
  'umbrella_log' => HttpCall.read(
    '/api/umbrella/${_seg(b, 'card')}/log/${_seg(b, 'log')}',
  ),
  'tokens' => HttpCall.read(
    '/api/tokens${b['path'] ?? ''}'
    '${str(b, 'query').isEmpty ? '' : '?${b['query']}'}',
  ),
  'session_transcript' => HttpCall.read(
    '/api/sessions/${_seg(b, 'id')}/transcript${_page(b)}',
  ),
  'image_get' => HttpCall.read(
    '/api/image/${_seg(b, 'folder')}/${_seg(b, 'file')}',
  ),
  'notes' => HttpCall.read('/api/notes?since=${_seg(b, 'since')}'),
  _ => null,
};

String _page(Json b) {
  for (final k in const ['before', 'after']) {
    if (b[k] case final num at) return '?$k=${at.toInt()}';
  }
  return '';
}

/// The request [kind] with [body] stands for, null when no route answers it.
HttpCall? callOf(String kind, Json body) {
  if (_read(kind, body) case final read?) return read;
  final args = objOr(body, 'args') ?? const <String, dynamic>{};
  final cut = kind.indexOf('_');
  if (cut < 0) return null;
  final verb = kind.substring(cut + 1).replaceAll('_', '-');
  return switch (kind.substring(0, cut)) {
    _ when kind == 'new_task' => HttpCall.write('/api/new-task', args),
    _ when kind == 'credits_fallback' => HttpCall.write(
      '/api/settings/credits-fallback',
      args,
    ),
    _ when kind == 'run_override' => HttpCall.write(
      '/api/settings/run-override',
      args,
    ),
    _ when kind == 'note_set' => HttpCall.write('/api/notes/set', args),
    'task' => HttpCall.write('/api/task/${_seg(body, 'card')}/$verb', args),
    'ask' when _askVerbs.contains(verb) => HttpCall.write(
      '/api/task/${_seg(body, 'card')}/ask/$verb',
      args,
    ),
    'merge' when verb == 'merge' || verb == 'dismiss' => HttpCall.write(
      '/api/merge/${_seg(body, 'group')}/$verb',
      args,
    ),
    'session' when _sessionVerbs.contains(verb) => HttpCall.write(
      '/api/sessions/$verb',
      args,
    ),
    _ => null,
  };
}

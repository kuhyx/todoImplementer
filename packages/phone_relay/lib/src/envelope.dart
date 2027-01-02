/// The opened request against `contracts/relay-request.schema.json`, before
/// anything runs (guard 2).
///
/// It checks the envelope and the body of each kind. The `args` in a body are
/// the body of the HTTP route, which the board checks itself as for a click.
library;

import 'package:phone_relay/src/kinds.dart';
import 'package:phone_relay/src/tree_diff.dart';

typedef _Check = bool Function(Object? value);

RegExp _whole(String pattern) => RegExp('^(?:$pattern)\$', unicode: true);

final RegExp _device = _whole('[0-9a-f-]{36}');
final RegExp _cardId = _whole('[A-Za-z0-9]{8}-[0-9]+');
final RegExp _group = _whole('[0-9a-f]{12}');
final RegExp _shotName = _whole(r'[A-Za-z0-9_.\/\-]+\.png');
final RegExp _log = _whole(r'[^\/]{1,64}');
final RegExp _session = _whole(
  '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}',
);
final RegExp _imageFolder = _whole(r'[A-Za-z0-9_\-]+');
final RegExp _imageFile = _whole(r'[A-Za-z0-9_\-]+\.[a-z0-9]{1,10}');
final RegExp _tokensPath = _whole(
  r'|\/plan-weeks|'
  r'\/(?:panel|session|items|ab|context-file|schema)(?:\/[^?#]{0,200})?',
);
final RegExp _stamp = _whole(r'[0-9TZa-f:.\-]{0,100}');

const _longestName = 200;
const _longestQuery = 2000;
const _required = {'kind', 'dev', 'sent_at', 'body'};
const Set<String> _top = {..._required, 'created', 'z'};

/// A whole number that is not below zero.
bool isCount(Object? value) => value is int && value >= 0;

_Check _like(RegExp pattern) =>
    (value) => value is String && pattern.hasMatch(value);

_Check _upTo(int most) =>
    (value) => value is String && value.runes.length <= most;

bool _isShot(Object? value) =>
    _upTo(_longestName)(value) && _like(_shotName)(value);

bool _isEmpty(Object? value) => value is Map && value.isEmpty;

final Map<String, _Check> _card = {'card': _like(_cardId)};
final Map<String, _Check> _merge = {'group': _like(_group), 'args': _isEmpty};

bool _isAny(Object? value) => true; // Its own check says more.

/// The exact members of the body of each kind that has more than `args`.
final Map<String, Map<String, _Check>> _shapes = {
  for (final kind in cardKinds.keys) kind: {..._card, 'args': _isAny},
  'merge_merge': _merge,
  'merge_dismiss': _merge,
  'task_detail': _card,
  'task_issues': _card,
  'umbrella': _card,
  'task_shot': {..._card, 'name': _isShot},
  'umbrella_log': {..._card, 'log': _like(_log)},
  'tokens': {'path': _like(_tokensPath), 'query': _upTo(_longestQuery)},
  'image_get': {'folder': _like(_imageFolder), 'file': _like(_imageFile)},
  'notes': {'since': _like(_stamp)},
  'snapshot_refresh': {},
  'notify_test': {},
  'image_upload': {'data_b64': (value) => value is String && value.isNotEmpty},
  'session_transcript': {'id': _like(_session)},
};

Map<String, _Check> _shapeOf(String kind) =>
    _shapes[kind] ?? const {'args': _isAny};

/// [req] with what the database left out: a missing body or `args` is empty,
/// and the mark of `session_mark` is null.
Json normalized(Json req) {
  final body = req.containsKey('body')
      ? req['body']
      : const <String, Object?>{};
  if (body is! Json) return req;
  final kind = '${req['kind']}';
  var args = body['args'];
  final takesArgs = _shapeOf(kind).containsKey('args');
  if (takesArgs && !body.containsKey('args')) args = const <String, Object?>{};
  if (kind == 'session_mark' && args is Json && !args.containsKey('mark')) {
    args = {...args, 'mark': null};
  }
  return {
    ...req,
    'body': {...body, if (takesArgs || body.containsKey('args')) 'args': args},
  };
}

/// What makes [req] break the schema, or null. Its kind is a known one.
String? problemOf(Json req) {
  if (!req.keys.toSet().containsAll(_required) || !_top.containsAll(req.keys)) {
    return 'request must hold exactly kind, dev, sent_at, body (and created)';
  }
  if (!_like(_device)(req['dev'])) return 'dev must be the per-install uuid';
  if (!isCount(req['sent_at']) ||
      (req.containsKey('created') && !isCount(req['created']))) {
    return 'sent_at and created must be counts of ms';
  }
  if (req.containsKey('z') && req['z'] != 1) return 'z must be 1';
  return _bodyProblem('${req['kind']}', req['body']);
}

String? _bodyProblem(String kind, Object? given) {
  if (given is! Json) return 'body must be an object';
  if (kind == 'session_transcript') return _transcriptProblem(given);
  final body = {...given};
  // Without the diff; the name of any file that is no image.
  if (kind == 'task_detail' && body['diff'] == false) body.remove('diff');
  if (kind == 'image_upload' && _upTo(_longestName)(body['name'])) {
    body.remove('name');
  }
  final shape = _shapeOf(kind);
  if (body.length != shape.length || !shape.keys.every(body.containsKey)) {
    final names = [for (final key in shape.keys.toList()..sort()) "'$key'"];
    return 'body must be exactly [${names.join(', ')}]';
  }
  if (body.containsKey('args') && body['args'] is! Json) {
    return 'args must be an object';
  }
  for (final MapEntry(:key, value: isGood) in shape.entries) {
    if (!isGood(body[key])) return '$key is not valid';
  }
  return null;
}

String? _transcriptProblem(Json body) {
  final pages = ['before', 'after'].where(body.containsKey).toList();
  if (!body.containsKey('id') ||
      pages.length > 1 ||
      body.length != pages.length + 1) {
    return 'body must be exactly {id} with at most one of before, after';
  }
  if (!_like(_session)(body['id'])) return 'id is not valid';
  return pages.every((page) => isCount(body[page]))
      ? null
      : 'offset is not valid';
}

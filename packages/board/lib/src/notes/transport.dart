/// Calls the tools of the todo app over HTTP (MCP).
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:board/src/notes/task.dart';
import 'package:board/src/text.dart';
import 'package:python_compat/python_compat.dart';

const List<int> _ladder = [1, 2, 5, 10, 30];

typedef _Reply = ({int status, String? session, String kind, String text});

/// The app forgot the session.
class _SessionGone implements Exception;

/// One session with the todo app; it starts a new one when the app forgot it.
///
/// One request runs at a time. After a request with no answer, each call fails
/// at once for 1, 2, 5, 10 and then 30 seconds.
class Transport {
  /// To the app at [url]; nothing is sent until the first call.
  new(
    this.url,
    this._token, {
    this.timeout = const Duration(seconds: 20),
    Duration Function()? clock,
  }) : _clock = clock ?? _uptime;

  static final Stopwatch _watch = Stopwatch()..start();
  static Duration _uptime() => _watch.elapsed;

  /// Where the app listens.
  final String url;

  /// How long one request may take.
  final Duration timeout;

  final String _token;
  final Duration Function() _clock;
  String? _session;
  Future<void>? _ready;
  Future<void> _last = Future.value();
  int _ids = 0;
  int _failures = 0;
  Duration _retryAt = Duration.zero;
  String _cause = '';

  /// Runs the tool [name] and returns its text.
  Future<String> callTool(String name, Map<String, Object?> arguments) async {
    final params = {'name': name, 'arguments': arguments};
    try {
      return _toolText(await request('tools/call', params));
    } on _SessionGone {
      _ready = null;
      _session = null;
    }
    try {
      return _toolText(await request('tools/call', params));
    } on _SessionGone {
      throw const TodoError('MCP session rejected again after re-initialising');
    }
  }

  /// Sends one request in a session and returns its `result`.
  Future<Map<String, Object?>> request(
    String method,
    Map<String, Object?> params,
  ) async {
    final ready = _ready ??= _start();
    try {
      await ready;
    } on Object {
      if (identical(_ready, ready)) _ready = null;
      rethrow;
    }
    return await _rpc(method, params);
  }

  Future<void> _start() async {
    await _rpc('initialize', {
      'protocolVersion': '2025-03-26',
      'capabilities': <String, Object?>{},
      'clientInfo': {'name': 'todoimpl', 'version': '1'},
    });
    await _post({'jsonrpc': '2.0', 'method': 'notifications/initialized'});
  }

  Future<Map<String, Object?>> _rpc(
    String method,
    Map<String, Object?> params,
  ) async {
    final id = ++_ids;
    final reply = await _post({
      'jsonrpc': '2.0',
      'id': id,
      'method': method,
      'params': params,
    });
    if (method == 'initialize' && (reply.session ?? '').isNotEmpty) {
      _session = reply.session;
    }
    if (reply.status == 404 && _session != null) throw _SessionGone();
    final message = _findReply(reply, id);
    if (message.containsKey('error')) {
      final error = message['error'];
      final detail = error is Map ? error['message'] ?? error : error;
      throw TodoError('MCP rpc error: ${pythonStrOf(detail)}');
    }
    final result = message['result'];
    if (result is Map<String, Object?>) return result;
    throw TodoError('MCP reply to $method has no result');
  }

  /// Waits for the request before it, then sends.
  Future<_Reply> _post(Map<String, Object?> body) async {
    final before = _last;
    final done = Completer<void>();
    _last = done.future;
    await before;
    try {
      if (_failures > 0 && _clock() < _retryAt) throw UnreachableError(_cause);
      return await _send(body);
    } finally {
      done.complete();
    }
  }

  Future<_Reply> _send(Map<String, Object?> body) async {
    final client = HttpClient()..findProxy = (_) => 'DIRECT';
    final _Reply reply;
    try {
      reply = await _exchange(client, body).timeout(timeout);
    } on TimeoutException {
      throw _fail('timeout');
    } on IOException catch (error) {
      final os = error is SocketException ? error.osError : null;
      final why = os == null
          ? '$error'
          : '<urlopen error [Errno ${os.errorCode}] ${os.message}>';
      throw _fail('cannot reach MCP server at $url: $why');
    } finally {
      client.close(force: true);
    }
    final status = reply.status;
    if (status < 400) {
      _failures = 0;
      return reply;
    }
    if (status == 404 && _session != null) return reply;
    // An app that gave no answer before says nothing about the token.
    if (_failures > 0) throw _fail('HTTP $status after timeouts');
    final hint = status == 401 || status == 403 ? ' (token rejected)' : '';
    throw TodoError('MCP server answered HTTP $status$hint');
  }

  Future<_Reply> _exchange(HttpClient client, Map<String, Object?> body) async {
    final request = await client.postUrl(Uri.parse(url));
    final bytes = utf8.encode(pythonJsonEncode(body));
    request
      ..persistentConnection = false
      ..contentLength = bytes.length
      ..headers.set('Content-Type', 'application/json')
      ..headers.set('Accept', 'application/json, text/event-stream')
      ..headers.set('Authorization', 'Bearer $_token');
    if (_session case final session?) {
      request.headers.set('Mcp-Session-Id', session);
    }
    request.add(bytes);
    final answer = await request.close();
    return (
      status: answer.statusCode,
      session: answer.headers.value('mcp-session-id'),
      kind: answer.headers.value('content-type') ?? '',
      text: await utf8.decodeStream(answer),
    );
  }

  UnreachableError _fail(String cause) {
    _cause = 'todo MCP not answering ($cause)';
    final wait = _ladder[min(_failures, _ladder.length - 1)];
    _retryAt = _clock() + Duration(seconds: wait);
    _failures += 1;
    return UnreachableError(_cause);
  }
}

Map<String, Object?> _findReply(_Reply reply, int id) {
  final text = reply.text;
  final found = reply.kind.startsWith('text/event-stream')
      ? _events(text)
      : [text];
  for (final raw in found) {
    try {
      final parsed = pythonJsonDecode(raw);
      if (parsed is Map<String, Object?> && parsed['id'] == id) return parsed;
    } on FormatException {
      continue;
    }
  }
  throw TodoError(
    'unparseable MCP reply to request $id: ${pythonReprOf(cut(text, 80))}',
  );
}

Iterable<String> _events(String text) sync* {
  for (final block in text.replaceAll('\r\n', '\n').split('\n\n')) {
    final data = block.split('\n').where((line) => line.startsWith('data:'));
    if (data.isEmpty) continue;
    yield data.map((line) => stripLeft(line.substring(5))).join('\n');
  }
}

String _toolText(Map<String, Object?> result) {
  final content = result['content'];
  if (content is! List) {
    throw const TodoError('MCP tool result has bad content');
  }
  final texts = [
    for (final item in content)
      if (item case {'text': final String text}) text,
  ];
  if (texts.isEmpty) throw const TodoError('MCP tool result has no text');
  final text = texts.join('\n');
  if (!pythonTruthOf(result['isError'])) return text;
  throw TodoError(text.startsWith('error: ') ? text.substring(7) : text);
}

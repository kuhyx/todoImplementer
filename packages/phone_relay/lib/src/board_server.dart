/// The board's own server on this PC, asked over HTTP as the page asks it.
///
/// A request of the phone so passes the same checks as a click (guard 4).
library;

import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:phone_relay/src/kinds.dart';
import 'package:phone_relay/src/tree_diff.dart';
import 'package:rtdb_relay_dart/rtdb_relay_pc.dart';

const int _mega = 1024 * 1024;

/// A larger answer is `too_large` for a phone (guard 7).
const int kLargestResult = 4 * _mega;

/// A node is deflated to a quarter and then sealed: this much still fits in
/// the 10 MB that a string of the database may have.
const int kLargestNode = 20 * _mega;

const _retried = {'internal', 'upstream_unavailable', 'conflict'};
const _codes = {
  400: 'bad_request',
  403: 'forbidden',
  404: 'not_found',
  409: 'disabled',
  500: 'internal',
  502: 'upstream_unavailable',
};

/// The server did not answer: it stops or starts.
class BoardAway implements Exception {
  /// Because of [why].
  const new(this.why);

  /// The reason.
  final String why;

  @override
  String toString() => 'the board does not answer: $why';
}

/// One answer of the server.
typedef Answer = ({int status, List<int> body, String type, String? tag});

/// The server at a port of this PC.
class BoardServer {
  /// With the [token] that its POSTs need.
  new({required this.port, required this.token});

  /// Its port on the loopback address.
  final int port;

  /// Proves that a POST comes from its page.
  final String token;

  final HttpClient _http = HttpClient()
    ..idleTimeout = const Duration(seconds: 5)
    ..autoUncompress = false;

  /// Reads [target]. With the [tag] of an old answer the status is 304 when it
  /// is still the same.
  ///
  /// [isBuilt]: never the answer that the last server left on the disk.
  Future<Answer> read(String target, {String? tag, bool isBuilt = false}) =>
      _ask('GET', target, {
        'If-None-Match': ?tag,
        if (isBuilt) 'Prefer': 'built',
      });

  /// Posts [body] to [target].
  Future<Answer> post(
    String target,
    List<int> body, {
    Map<String, String> headers = const {},
  }) => _ask('POST', target, {
    'Origin': 'http://127.0.0.1:$port',
    'X-Todoimpl-Token': token,
    'X-Todoimpl-Via': 'phone',
    ...headers,
  }, body);

  /// Does [call], as a click or as a look of the page.
  Future<Answer> send(Call call) =>
      call.lane == .act ? post(call.target, bytesOf(call)) : read(call.target);

  Future<Answer> _ask(
    String method,
    String target,
    Map<String, String> headers, [
    List<int>? body,
  ]) async {
    try {
      final request = await _http.openUrl(
        method,
        Uri.parse('http://127.0.0.1:$port$target'),
      );
      request.headers.set('Accept-Encoding', 'identity');
      headers.forEach(request.headers.set);
      if (body != null) {
        request
          ..contentLength = body.length
          ..add(body);
      }
      final response = await request.close();
      final bytes = await response.fold(
        BytesBuilder(copy: false),
        (all, part) => all..add(part),
      );
      return (
        status: response.statusCode,
        body: bytes.takeBytes(),
        type: response.headers.value('Content-Type') ?? '',
        tag: response.headers.value('ETag'),
      );
    } on IOException catch (error) {
      throw BoardAway('$error');
    }
  }

  /// Ends every connection.
  void close() => _http.close(force: true);
}

Object? _jsonOf(List<int> body) {
  try {
    return jsonDecode(utf8.decode(body));
  } on FormatException {
    return null;
  }
}

/// The error that [answer] tells, or one by its status.
RequestError refusalOf(Answer answer) {
  final code = _codes[answer.status] ?? 'internal';
  final message = 'HTTP ${answer.status}';
  final (named, said) = switch (_jsonOf(answer.body)) {
    {'error': {'code': final String code, 'message': final String text}}
        when text.isNotEmpty =>
      (code, text),
    {'error': {'code': final String code}} => (code, message),
    {'error': final String text} => (code, text),
    _ => (code, message),
  };
  return RequestError(named, said, retry: _retried.contains(named));
}

/// The data of a good [answer]: its JSON object without `ok: true`, a picture
/// as base64, text as `{text}`. Data over [limit] is `too_large`.
Json dataOf(Answer answer, {int limit = kLargestResult}) {
  if (answer.status != HttpStatus.ok) throw refusalOf(answer);
  final (:type, :body, status: _, tag: _) = answer;
  final isPicture = type.startsWith('image/');
  if ((isPicture ? (body.length + 2) ~/ 3 * 4 : body.length) > limit) {
    throw RequestError('too_large', 'the answer is over ${limit ~/ _mega} MB');
  }
  if (type == 'image/png') return {'png_b64': base64.encode(body)};
  if (isPicture) return {'data_b64': base64.encode(body), 'type': type};
  if (!type.startsWith('application/json')) {
    return {'text': utf8.decode(body, allowMalformed: true)};
  }
  return switch (jsonDecode(utf8.decode(body))) {
    // An `ok: false` is data: the phone tells a refusal from a success by it.
    final Json data => data['ok'] == true ? ({...data}..remove('ok')) : data,
    final data => {'data': data},
  };
}

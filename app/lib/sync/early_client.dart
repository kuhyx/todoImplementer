/// The HTTP client of the PC page: its first reads were sent by
/// `web/index.html` while the engine loaded, so the board and a linked card
/// are there when the app asks (kuhy, 2026-12-23: a load takes 1 s at most).
library;

import 'dart:convert';

import 'package:http/http.dart' as http;

/// Hands out the body read ahead from a target, once: null when there is
/// none, a null body when that read failed.
typedef TakeEarly = Future<String?>? Function(String target);

/// Sends through [inner], except a GET whose answer [take] already has.
class EarlyClient extends http.BaseClient {
  /// Creates the client.
  new(this.inner, this.take);

  /// Sends what was not read ahead.
  final http.Client inner;

  /// The answers read ahead.
  final TakeEarly take;

  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) async {
    final url = request.url;
    final text = request.method == 'GET'
        ? await take(url.hasQuery ? '${url.path}?${url.query}' : url.path)
        : null;
    if (text == null) return await inner.send(request);
    return http.StreamedResponse(
      Stream.value(utf8.encode(text)),
      200,
      request: request,
      headers: const {'content-type': 'application/json; charset=utf-8'},
    );
  }

  @override
  void close() => inner.close();
}

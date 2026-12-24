/// The HTTP client that tells the wait it works for ([LoadTrack.current])
/// when the request is out, when the answer starts and how much of it is here.
library;

import 'dart:async';

import 'package:http/http.dart' as http;
import 'package:todo_implementer/sync/load_steps.dart';

/// Sends through [inner] and reports the steps.
class StepClient extends http.BaseClient {
  /// Creates the client.
  new(this.inner);

  /// Sends the requests.
  final http.Client inner;

  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) async {
    final track = LoadTrack.current;
    if (track == null) return await inner.send(request);
    track
      ..at(LoadStep.write)
      ..at(LoadStep.ask);
    final reply = await inner.send(request);
    track.at(LoadStep.download);
    final of = reply.contentLength;
    var bytes = 0;
    return http.StreamedResponse(
      reply.stream.transform(
        StreamTransformer.fromHandlers(
          handleData: (chunk, out) {
            bytes += chunk.length;
            track.got(bytes, of: of);
            out.add(chunk);
          },
          handleDone: (out) {
            track.loaded();
            out.close();
          },
        ),
      ),
      reply.statusCode,
      contentLength: of,
      request: reply.request,
      headers: reply.headers,
      isRedirect: reply.isRedirect,
      persistentConnection: reply.persistentConnection,
      reasonPhrase: reply.reasonPhrase,
    );
  }

  @override
  void close() => inner.close();
}

/// The HTTP client that tells the wait it works for ([LoadTrack.current])
/// when the request is out, when the answer starts and how much of it is here.
library;

import 'dart:async';
import 'dart:math';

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
    if (track.isDropped) throw http.RequestAbortedException(request.url);
    track
      ..at(LoadStep.write)
      ..at(LoadStep.ask);
    final reply = await inner.send(
      track.step == LoadStep.write ? _Told(request, track) : request,
    );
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

/// How much of a body goes out before the count moves.
const int _kPiece = 16 * 1024;

/// A request that tells its [LoadTrack] how far it is on its way out. The
/// client below listens to the body once it is connected, not before.
class _Told extends http.BaseRequest with http.Abortable {
  new(this._inner, this._track) : super(_inner.method, _inner.url) {
    headers.addAll(_inner.headers);
    contentLength = _inner.contentLength;
    persistentConnection = _inner.persistentConnection;
    followRedirects = _inner.followRedirects;
    maxRedirects = _inner.maxRedirects;
  }

  final http.BaseRequest _inner;
  final LoadTrack _track;

  @override
  Future<void> get abortTrigger => _track.dropped;

  @override
  http.ByteStream finalize() {
    super.finalize();
    _track.sending(SendPhase.connect);
    return http.ByteStream(_out(_inner.finalize()));
  }

  Stream<List<int>> _out(Stream<List<int>> body) async* {
    final of = contentLength;
    var bytes = 0;
    _track.sending(SendPhase.upload, of: of);
    await for (final chunk in body) {
      for (var at = 0; at < chunk.length; at += _kPiece) {
        final piece = chunk.sublist(at, min(at + _kPiece, chunk.length));
        yield piece;
        bytes += piece.length;
        _track.sending(SendPhase.upload, bytes: bytes, of: of);
      }
    }
    _track.sending(SendPhase.reply);
  }
}

/// What answers each kind of request.
library;

import 'dart:convert';

import 'package:phone_relay/src/board_server.dart';
import 'package:phone_relay/src/guards.dart';
import 'package:phone_relay/src/kinds.dart';
import 'package:phone_relay/src/night.dart';
import 'package:phone_relay/src/pinger.dart';
import 'package:phone_relay/src/publisher.dart';
import 'package:phone_relay/src/tree_diff.dart';
import 'package:rtdb_relay_dart/rtdb_relay_pc.dart';

const int _largestFile = 6 * 1024 * 1024;
const _awayFor = Duration(seconds: 10);

/// The end that the first bytes of a picture prove, or null.
String? pictureKind(List<int> data) {
  bool has(int at, List<int> magic) =>
      data.length >= at + magic.length &&
      isSame(data.sublist(at, at + magic.length), magic);
  return switch (data) {
    _ when has(0, const [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]) =>
      'png',
    _ when has(0, const [0xff, 0xd8, 0xff]) => 'jpg',
    _ when has(0, ascii.encode('GIF87a')) || has(0, ascii.encode('GIF89a')) =>
      'gif',
    _ when has(0, ascii.encode('RIFF')) && has(8, ascii.encode('WEBP')) =>
      'webp',
    _ => null,
  };
}

/// Puts one file of the phone where the page puts its own; a task names it by
/// the id of the answer. So a task takes any number of pictures.
Future<Json> _upload(BoardServer board, Json body) async {
  RequestError bad(String why) => RequestError('bad_request', why);
  final List<int> data;
  try {
    data = base64.decode('${body['data_b64']}');
  } on FormatException {
    throw bad('data_b64 is no base64');
  }
  final kind = pictureKind(data);
  final name = '${body['name'] ?? ''}';
  if (kind == null && name.isEmpty) {
    throw bad('not a png, jpeg, webp or gif image');
  }
  if (data.length > _largestFile) throw bad('file over 6 MB');
  final shown = name.isEmpty ? 'image.$kind' : name;
  final answer = await board.post(
    '/api/upload',
    data,
    headers: {'X-Todoimpl-Name': Uri.encodeComponent(shown)},
  );
  return dataOf(answer);
}

/// A handler for each kind. By day each request says that a phone looks.
Map<String, RelayHandler> handlersOf(
  BoardServer board,
  Publisher publisher,
  Pinger pinger, {
  required Night night,
  DateTime Function() clock = DateTime.now,
  Duration awayFor = _awayFor,
}) {
  // A server that stops ends this worker as well. The next one then answers
  // the request; an error now would be the answer for good.
  Future<Json> data(Future<Json> Function() ask) async {
    try {
      return {'data': await ask()};
    } on BoardAway {
      await Future<void>.delayed(awayFor);
      rethrow;
    }
  }

  Json bodyOf(Json request) => request['body']! as Json;
  final table = <String, RelayHandler>{
    for (final MapEntry(key: kind, value: callOf) in routedKinds.entries)
      kind: (request) =>
          data(() async => dataOf(await board.send(callOf(bodyOf(request))))),
    'image_upload': (request) => data(() => _upload(board, bodyOf(request))),
    'notify_test': (request) => pinger.test('${request['dev']}'),
    'snapshot_refresh': (_) async {
      await publisher.refreshAll();
      return {};
    },
  };
  return table.map(
    (kind, handler) => MapEntry(kind, (request) async {
      if (night.has(clock())) throw const RequestError('disabled', 'night');
      publisher.touch();
      return await handler(request);
    }),
  );
}

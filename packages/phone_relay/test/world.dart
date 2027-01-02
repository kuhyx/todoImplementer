import 'dart:convert';
import 'dart:io';

import 'package:crdt_sync/crdt_sync.dart' show Argon2Params;
import 'package:phone_relay/src/board_server.dart';
import 'package:phone_relay/src/connection.dart';
import 'package:phone_relay/src/packs.dart';
import 'package:phone_relay/src/signals.dart';
import 'package:phone_relay/src/tree_diff.dart';
import 'package:phone_relay/src/worker.dart';
import 'package:rtdb_relay_dart/rtdb_relay_pc.dart';
import 'package:rtdb_relay_dart/rtdb_relay_testing.dart';
import 'package:test/test.dart';

const device = '2e7ce595-0a13-48e0-9bf2-cf7282a66964';
const _fast = Argon2Params(memoryKiB: 8, iterations: 1, parallelism: 1);

/// The server of the board: it answers what a test says.
class FakeBoard {
  new _(this._server) {
    _server.listen(_serve);
  }

  static Future<FakeBoard> start() async =>
      FakeBoard._(await HttpServer.bind(InternetAddress.loopbackIPv4, 0));

  final HttpServer _server;

  int get port => _server.port;

  /// What each GET answers.
  final Map<String, Object?> pages = {
    '/api/board': {'tasks': <Object?>[]},
    '/api/usage': {'used': 1},
    '/api/sessions': {'sessions': <Object?>[]},
    '/api/merges': {'merges': <Object?>[]},
  };

  /// The POSTs: path, body and headers.
  final List<({String path, String body, HttpHeaders headers})> posts = [];

  Future<void> close() => _server.close(force: true);

  Future<void> _serve(HttpRequest request) async {
    final text = await latin1.decodeStream(request);
    final path = request.uri.path;
    final out = request.response..headers.contentType = ContentType.json;
    if (request.method == 'POST') {
      posts.add((path: path, body: text, headers: request.headers));
      out.write(jsonEncode({'ok': true, 'count': posts.length}));
    } else if (pages[path] case final page?) {
      final body = jsonEncode(page);
      final tag = '"${body.hashCode}"';
      out.headers.set('ETag', tag);
      if (request.headers.value('If-None-Match') == tag) {
        out.statusCode = 304;
      } else {
        out.write(body);
      }
    } else {
      out
        ..statusCode = 404
        ..write('{"error":{"code":"not_found","message":"no $path"}}');
    }
    await out.close();
  }
}

/// A worker between a board and a database, both fake.
class World {
  new _(this.db, this.board, this.home, Map<String, String> environment) {
    final connection = Connection({
      'HOME': home.path,
      'TODOIMPL_NIGHT': 'off',
      ...environment,
    });
    at = Endpoint(db.url, () async => token);
    _connection = connection;
  }

  static Future<World> make([
    Map<String, String> environment = const {},
  ]) async {
    final home = Directory.systemTemp.createTempSync('relay');
    final world = World._(
      await LiveRtdb.start(),
      await FakeBoard.start(),
      home,
      environment,
    );
    File('${home.path}/.config/crdt-sync/password')
      ..createSync(recursive: true)
      ..writeAsStringSync('secret\n');
    addTearDown(world.close);
    return world;
  }

  final LiveRtdb db;
  final FakeBoard board;
  final Directory home;
  late final Endpoint at;
  late final Connection _connection;

  /// What the board was told.
  final List<(Banner, String?)> said = [];
  final List<String> log = [];

  final List<RelayWorker> _workers = [];
  int _requests = 0;

  /// The phone.
  late final RtdbClient phone;

  /// Starts a worker and waits until it serves.
  Future<RelayWorker> serve() async {
    final worker = begin();
    await worker.ready;
    if (_workers.length == 1) await unlock();
    return worker;
  }

  /// Connects the phone.
  Future<RtdbClient> unlock() async =>
      phone = await _connection.open(at, params: _fast);

  /// Starts a worker.
  RelayWorker begin() {
    final worker = RelayWorker(
      BoardServer(port: board.port, token: 'board-token'),
      connection: _connection,
      root: home.path,
      release: (version: '1.2', build: 'abc'),
      signals: Signals((banner, cause) => said.add((banner, cause))),
      log: (level, text) => log.add('$level $text'),
      endpoint: at,
      params: _fast,
      retries: const [Duration(milliseconds: 50)],
    );
    _workers.add(worker);
    worker.run().ignore();
    return worker;
  }

  String path(String below) => '${relayLayout.root}/$below';

  /// Writes a request as the app does, and returns its id.
  Future<String> ask(String kind, Json body, {Json more = const {}}) async {
    final now = DateTime.now().millisecondsSinceEpoch;
    final rid = ulid(now, _requests++);
    await phone.put(path('requests/$rid/req'), {
      'kind': kind,
      'dev': device,
      'created': kServerTime,
      'sent_at': now,
      'body': body,
      ...more,
    });
    return rid;
  }

  /// Waits for the result of [rid].
  Future<Json> result(String rid) async {
    await eventually(() => db.at(path('requests/$rid/result')) != null);
    return (await phone.get(path('requests/$rid/result')))! as Json;
  }

  /// The node as the phone builds it: the pack, then each delta.
  Future<Object?> shown(String name) async {
    final rev = (await phone.get(path('rev/$name')))! as int;
    final pack = (await phone.get(path('pack/$name')))! as Json;
    var value = unpacked(pack['z']! as String);
    var id = pack['id'];
    for (var step = (pack['rev']! as int) + 1; step <= rev; step++) {
      final delta =
          (await phone.get(path('delta/$name/${deltaKey(step)}')))! as Json;
      expect(delta['was'], id);
      value = apply(value, unpacked(delta['z']! as String));
      id = delta['id'];
    }
    return value;
  }

  Future<void> close() async {
    for (final worker in _workers) {
      await worker.stop(drain: Duration.zero);
    }
    await board.close();
    await db.close();
    home.deleteSync(recursive: true);
  }
}

/// A ULID of the time [ms].
String ulid(int ms, int count) {
  const digits = '0123456789ABCDEFGHJKMNPQRSTVWXYZ';
  var left = ms;
  var time = '';
  for (var i = 0; i < 10; i++) {
    time = digits[left % 32] + time;
    left ~/= 32;
  }
  return time + '$count'.padLeft(16, '0');
}

/// The PC page's link to the server that served it: each relay kind goes out
/// as the HTTP route it stands for ([callOf]) and each worker node is its
/// GET route, polled. The same worker code answers both, so the pages above
/// cannot tell the two transports apart (DOCS-native-app.md, "PC page").
library;

import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/model/sessions.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/http_calls.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/usage_relay.dart';

/// How often each node is read while the page is in view. A write reads again
/// at once, so these only pace what others change (T2692).
const kPollBoard = Duration(seconds: 3);

/// `GET /api/sessions`.
const kPollSessions = Duration(seconds: 10);

/// `GET /api/usage` and `GET /api/merges`.
const kPollSlow = Duration(seconds: 20);

/// How long the server may hold a board read until something changes: one
/// request in place of eight, and the change shows at once (2026-12-24).
const kHold = Duration(seconds: 25);

/// How long after a board read the next one goes out while the tab is out of
/// view and only the notifications wait for it.
const kPollAway = Duration(seconds: 10);

/// When a node is read again after a held read broke off (a deploy).
const kHeldRetry = Duration(seconds: 1);

/// How long one read may take. A read that never answered used to be the
/// node's last: the board stood still until a reload (2026-12-23).
const kReadPatience = Duration(seconds: 35);

/// The error codes a resend may fix (`relay/bridge.py` RETRY).
const _retry = {'internal', 'upstream_unavailable', 'conflict'};

/// Codes of a refusal whose body names none (`http/reply.py` STATUS).
const _codeOf = {
  400: 'bad_request',
  403: 'forbidden',
  404: 'not_found',
  409: 'disabled',
  502: 'upstream_unavailable',
};

/// Board, sessions and usage over this origin's HTTP API.
class HttpRelay implements PcRelay, UsageRelay {
  /// Creates the relay; [base] is the page's origin.
  new({required this.client, required this.base, required this.csrf}) {
    hidden.addListener(() {
      if (!hidden.value) refresh();
    });
  }

  /// Sends the requests.
  final http.Client client;

  /// What the targets resolve against.
  final Uri base;

  /// The page's CSRF token.
  final String csrf;

  /// Whether the server answered the last read.
  final ValueNotifier<bool> online = ValueNotifier(true);

  /// Whether the page's tab is out of view: nothing is read until it is back.
  final ValueNotifier<bool> hidden = ValueNotifier(false);

  /// Whether the board is read also while the tab is out of view, for the
  /// notifications (`notify/desk_notes.dart`).
  bool boardAway = false;

  /// The build that answered the last node read, '' before the first.
  final ValueNotifier<String> build = ValueNotifier('');

  /// How many node reads were answered: while it moves, [build] is right.
  int heard = 0;

  final Set<VoidCallback> _readers = {};

  /// The board's listeners share one read; a second would hold a second
  /// request at the server.
  final Set<MultiStreamController<Board>> _boards = {};
  StreamSubscription<Board>? _boardRead;
  Board? _board;

  /// Every new body of [target], the current one first; read each [every]
  /// and at once after a write. With [held] the server answers when there is
  /// something new, or after [kHold]. A paused listener reads nothing, and
  /// neither does a hidden tab, but for a node read [away].
  Stream<Json> node(
    String target,
    Duration every, {
    bool held = false,
    bool Function()? away,
  }) {
    Timer? timer;
    // The tag of the body shown. `"0"` is no body's: a fetch that names a tag
    // never takes an old answer out of the browser's cache.
    var tag = '"0"';
    String? last; // the body itself, of an answer without a tag (read ahead)
    var busy = false;
    var again = false;
    var failed = 0;
    late final StreamController<Json> out;
    Future<void> read() async {
      if (out.isPaused || (hidden.value && !(away?.call() ?? false))) return;
      if (busy) {
        again = true;
        return;
      }
      busy = true;
      timer?.cancel();
      var next = every;
      final took = Stopwatch()..start();
      final holds = held && tag != '"0"' && failed == 0;
      try {
        final reply = await _stepped(
          () => client.get(
            base.resolve(target),
            headers: {
              'If-None-Match': tag,
              'Prefer': holds ? 'delta, wait=${kHold.inSeconds}' : 'delta',
            },
          ),
        ).timeout(kReadPatience);
        failed = 0;
        online.value = true;
        build.value = reply.headers['x-todoimpl-build'] ?? build.value;
        heard++;
        final now = reply.headers['etag'];
        if (reply.statusCode == 200 && out.hasListener) {
          if (now == null || last != null) {
            final text = utf8.decode(reply.bodyBytes);
            if (text != last) {
              if (jsonDecode(text) case final Json body) out.add(body);
            }
            last = now == null ? text : null;
          } else if (now != tag) {
            if (jsonDecode(utf8.decode(reply.bodyBytes)) case final Json body) {
              out.add(body);
            }
          }
          tag = now ?? '"0"';
        }
        // The server waited already; one that answers at once is asked at
        // [every], or a server that never holds would be asked without end.
        if (holds && took.elapsed >= every) next = Duration.zero;
      } on FormatException {
        // Not JSON: a proxy's error page. The next read decides.
      } on Object {
        // Whatever ended it, the next read still comes. A held read ends with
        // the server's restart: only a second failure says it is away.
        failed++;
        if (holds) next = kHeldRetry;
        online.value = holds;
      }
      busy = false;
      if (!out.hasListener) return;
      if (hidden.value && next < kPollAway) next = kPollAway;
      if (again) {
        again = false;
        unawaited(read());
      } else {
        timer = Timer(next, () => unawaited(read()));
      }
    }

    void kick() => unawaited(read());
    out = StreamController<Json>(
      onListen: () {
        _readers.add(kick);
        kick();
      },
      onResume: kick,
      onCancel: () {
        timer?.cancel();
        _readers.remove(kick);
      },
    );
    return out.stream;
  }

  /// Reads every listened node now.
  void refresh() {
    for (final read in _readers.toList()) {
      read();
    }
  }

  @override
  Stream<Board> boards() => Stream.multi((out) {
    _boards.add(out);
    if (_board case final shown?) out.add(shown);
    _boardRead ??=
        node('/api/board', kPollBoard, held: true, away: () => boardAway)
            .map(Board.fromJson)
            .listen(
              (board) {
                _board = board;
                for (final each in _boards.toList()) {
                  each.add(board);
                }
              },
              onError: (Object error, StackTrace trace) {
                for (final each in _boards.toList()) {
                  each.addError(error, trace);
                }
              },
            );
    out.onCancel = () {
      _boards.remove(out);
      if (_boards.isNotEmpty) return null;
      final read = _boardRead;
      _boardRead = _board = null;
      return read?.cancel();
    };
  });

  /// The page polls its own server: the board it shows is the fresh one.
  @override
  Future<Board?> fresh() async => _board;

  @override
  Stream<List<MergeSuggestion>> merges() =>
      node('/api/merges', kPollSlow).map(mergesOf);

  /// The sessions page's feed.
  Stream<SessionList> sessions() =>
      node('/api/sessions', kPollSessions).map(SessionList.fromJson);

  @override
  Stream<Json> usage() => node('/api/usage', kPollSlow);

  @override
  Json? cachedDetail(String card) => null;

  @override
  Future<RelayOutcome> tokens(String path, String query) =>
      send('tokens', {'path': path, 'query': query});

  // The page is served by the PC it asks: nothing is kept for it.
  @override
  Json? kept(String path, String query) => null;

  @override
  Json? keptUsage() => null;

  @override
  Future<RelayOutcome> freshUsage() async => RelayOk(await usage().first);

  @override
  Future<RelayOutcome> send(
    String kind,
    Json body, {
    Duration? timeout,
    String? rid,
  }) async {
    if (kind == 'snapshot_refresh') {
      refresh();
      return const RelayOk({});
    }
    final call = callOf(kind, body);
    if (call == null && kind != 'image_upload') {
      return RelayFailed(code: 'unsupported', error: 'no route for $kind');
    }
    final reply = call == null ? _upload(body) : request(call);
    // The page draws the card in Done until this answers (`done_now.dart`):
    // one never answered kept a card at work there (2026-12-23).
    final patience =
        timeout ?? (kind == 'task_done_manually' ? kReadPatience : null);
    if (patience == null) return await reply;
    return await reply.timeout(
      patience,
      onTimeout: () => RelayFailed(
        code: 'timeout',
        error: 'no answer to $kind from the server in $patience',
        retry: true,
      ),
    );
  }

  /// Sends one [call]; a write makes every page read again at once.
  Future<RelayOutcome> request(HttpCall call) => _outcome(
    () => call.method == 'GET'
        ? client.get(base.resolve(call.target))
        : client.post(
            base.resolve(call.target),
            headers: {
              'Content-Type': 'application/json',
              'X-Todoimpl-Token': csrf,
            },
            body: utf8.encode(jsonEncode(call.body)),
          ),
    write: call.method == 'POST',
  );

  /// `image_upload` is `POST /api/upload` with the bytes themselves.
  Future<RelayOutcome> _upload(Json body) => _outcome(
    () => client.post(
      base.resolve('/api/upload'),
      headers: {
        'Content-Type': 'application/octet-stream',
        'X-Todoimpl-Token': csrf,
        'X-Todoimpl-Name': Uri.encodeComponent(str(body, 'name', 'image.png')),
      },
      body: base64Decode(str(body, 'data_b64')),
    ),
    write: false,
  );

  /// Sends [ask], step by step for the wait around it.
  Future<http.Response> _stepped(Future<http.Response> Function() ask) async {
    final track = LoadSteps.current?.track(Steps.pageRequest);
    if (track == null) return await ask();
    try {
      final reply = await track.run(ask);
      track.at(LoadStep.open);
      return reply;
    } finally {
      // Read and shown in the same go: the page's own step comes next.
      scheduleMicrotask(track.done);
    }
  }

  Future<RelayOutcome> _outcome(
    Future<http.Response> Function() ask, {
    required bool write,
  }) async {
    try {
      final reply = await _stepped(ask);
      if (write) refresh();
      return replyOutcome(reply);
    } on Object catch (error) {
      // `on Object`: transport Errors and Exceptions both reach the user.
      return RelayFailed(code: 'offline', error: '$error', retry: true);
    }
  }
}

/// The relay's result for [reply] (`relay/bridge.py` data_of and refusal).
RelayOutcome replyOutcome(http.Response reply) {
  final type = reply.headers['content-type'] ?? '';
  if (reply.statusCode != 200) return _refusal(reply);
  if (type.startsWith('image/')) {
    final data = base64Encode(reply.bodyBytes);
    return RelayOk(
      type == 'image/png'
          ? {'png_b64': data}
          : {'data_b64': data, 'type': type},
    );
  }
  final text = utf8.decode(reply.bodyBytes, allowMalformed: true);
  if (!type.startsWith('application/json')) return RelayOk({'text': text});
  final body = jsonDecode(text);
  if (body is! Json) return RelayOk({'data': body});
  return RelayOk({
    for (final MapEntry(:key, :value) in body.entries)
      if (key != 'ok' || value != true) key: value,
  });
}

RelayFailed _refusal(http.Response reply) {
  var code = _codeOf[reply.statusCode] ?? 'internal';
  var message = 'HTTP ${reply.statusCode}';
  try {
    final body = jsonDecode(utf8.decode(reply.bodyBytes));
    final error = body is Json ? body['error'] : null;
    if (error is Json && error['code'] is String) {
      code = error['code'] as String;
      message = str(error, 'message', message);
    } else if (error is String) {
      message = error;
    }
  } on FormatException {
    // No JSON body: the status names it.
  }
  return RelayFailed(code: code, error: message, retry: _retry.contains(code));
}

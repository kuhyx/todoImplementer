import 'dart:convert';
import 'dart:io';

/// A todo app that keeps its notes in memory.
class FakeApp {
  new _(this._server) {
    _server.listen(_answer);
  }

  static Future<FakeApp> start() async =>
      FakeApp._(await HttpServer.bind(InternetAddress.loopbackIPv4, 0));

  final HttpServer _server;

  /// The text of each note: its title, an empty line, its body.
  final Map<String, String> notes = {};
  final Set<String> closed = {};

  /// The notes that it changed, in their order.
  final List<String> changed = [];

  /// The methods it got.
  final List<String> methods = [];

  /// The next answers have these codes and no text.
  final List<int> failures = [];
  int _sessions = 0;
  String? _session;

  String get url => 'http://127.0.0.1:${_server.port}/mcp';

  /// Forgets the session, as a new start of the app does.
  void forget() => _session = null;

  Future<void> stop() => _server.close(force: true);

  Future<void> _answer(HttpRequest request) async {
    final body = await utf8.decodeStream(request);
    final response = request.response;
    final asked = jsonDecode(body) as Map<String, Object?>;
    final method = asked['method']! as String;
    methods.add(method);
    final isStart = method == 'initialize';
    if (isStart) _session = 'session ${++_sessions}';
    if (failures.isNotEmpty) {
      response.statusCode = failures.removeAt(0);
    } else if (!isStart &&
        request.headers.value('mcp-session-id') != _session) {
      response.statusCode = 404;
    } else if (asked['id'] case final id?) {
      if (isStart) response.headers.set('Mcp-Session-Id', _session!);
      response.headers.contentType = ContentType('text', 'event-stream');
      final result = isStart ? <String, Object?>{} : _tool(asked['params']);
      final event = jsonEncode({'id': id, 'result': result});
      response.add(utf8.encode(': wait\n\ndata: $event\n\n'));
    }
    await response.close();
  }

  List<String> get _ideas => [
    for (final MapEntry(:key, :value) in notes.entries)
      if (!closed.contains(key))
        '$key\ttodo\tlow\t-\t${value.split('\n').first}',
  ];

  Map<String, Object?> _tool(Object? params) {
    if (params case {
      'name': 'update_task',
      'arguments': {'id': final String id},
    }) {
      changed.add(id);
    }
    final (text, isError) = switch (params) {
      {'arguments': {'id': final String id}} when !notes.containsKey(id) => (
        'error: id: no live note with id $id',
        true,
      ),
      {
        'name': 'update_task',
        'arguments': {'id': final String id, 'body': final String body},
      } =>
        (notes[id] = '${notes[id]!.split('\n').first}\n\n$body', false),
      {'name': 'list_tasks', 'arguments': {'no_repo': true}} => (
        _ideas.isEmpty ? 'no tasks match' : _ideas.join('\n'),
        false,
      ),
      {'name': 'close_task', 'arguments': {'id': final String id}} => (
        '${closed.add(id)}',
        false,
      ),
      {'name': 'get_task', 'arguments': {'id': final String id}} => (
        'id: $id\nstatus: ${closed.contains(id) ? 'done' : 'todo'}\n'
            'priority: low\nrepo: kuhyx/demo\n---\n${notes[id]}',
        false,
      ),
      _ => ('error: what?', true),
    };
    return {
      'content': [
        {'type': 'text', 'text': text},
      ],
      'isError': isError,
    };
  }
}

/// The notes of the todo app, read and changed through its tools.
library;

import 'dart:io';

import 'package:board/src/notes/compact.dart';
import 'package:board/src/notes/items.dart';
import 'package:board/src/notes/parse.dart';
import 'package:board/src/notes/task.dart';
import 'package:board/src/notes/transport.dart';
import 'package:board/src/notes/umbrella.dart';
import 'package:python_compat/python_compat.dart';

/// Where the todo app listens.
const String todoUrl = 'http://127.0.0.1:8735/mcp';

/// Every failure is a [TodoError].
///
/// It has no lock of its own: wait for one change before the next one.
class TodoClient {
  /// To the app at [url].
  new(String url, String token) : _transport = Transport(url, token);

  /// With the address and the token that [env] names.
  factory of(Map<String, String> env) {
    String? given(String name) => switch (env[name]) {
      null || '' => null,
      final value => value,
    };
    final path =
        given('TODOIMPL_MCP_TOKEN_FILE') ??
        '${given('HOME') ?? '/'}/.config/todo-mcp-client/token';
    final String token;
    try {
      token = pythonStrip(File(path).readAsStringSync());
    } on FileSystemException catch (error) {
      final why = error.osError?.message ?? error.message;
      throw TodoError('cannot read MCP token file $path: $why');
    }
    if (token.isEmpty) throw TodoError('MCP token file $path is empty');
    return TodoClient(given('TODOIMPL_MCP_URL') ?? todoUrl, token);
  }

  final Transport _transport;

  /// The note [id].
  Future<Task> getTask(String id) async =>
      parseDetail(await _transport.callTool('get_task', {'id': id}));

  /// The open notes without a repo; they have no body.
  Future<List<Task>> listIdeas() async =>
      parseList(await _transport.callTool('list_tasks', {'no_repo': true}));

  /// Gives the note [id] a new text.
  Future<void> setBody(String id, String body) =>
      _transport.callTool('update_task', {'id': id, 'body': body});

  /// Marks the note [id] done. The app refuses empty [evidence].
  Future<void> closeTask(String id, String evidence) =>
      _transport.callTool('close_task', {'id': id, 'evidence': evidence});

  /// Marks one section done, and its note when no open section is left.
  ///
  /// It changes nothing when the section is not where [item] says.
  Future<void> closeItem(Item item, String evidence) async {
    final id = item.noteId;
    if (pythonStrip(evidence).isEmpty) {
      throw const TodoError('evidence: required, not blank');
    }
    final task = await getTask(id);
    // Its sections are its tasks, and a task is closed by its box.
    if (isUmbrella(task.body)) return await closeTask(id, evidence);
    var parts = splitItems(task);
    final now = parts.elementAtOrNull(item.index);
    if (now == null || now.title != item.title) {
      final title = pythonReprOf(item.title);
      throw TodoError('section $title moved or gone in note $id');
    }
    final isWhole = sections(task.body).isEmpty;
    if (!isWhole && now.status != 'done') {
      final body = markDone(task.body, item.index, evidence);
      await setBody(id, compact(body));
      parts = splitItems(await getTask(id));
    }
    if (isWhole || parts.every((part) => part.status == 'done')) {
      await closeTask(id, evidence);
    }
  }

  /// Changes the text of the note [id] with [change]; it reads the note first.
  Future<void> editBody(String id, String Function(String body) change) async {
    final task = await getTask(id);
    final body = compact(change(task.body));
    if (body != task.body) await setBody(id, body);
  }
}

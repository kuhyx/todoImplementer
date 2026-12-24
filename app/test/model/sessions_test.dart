import 'package:flutter_test/flutter_test.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/model/sessions.dart';
import 'package:todo_implementer/model/sessions_view.dart';
import 'package:todo_implementer/model/transcript.dart';

import '../support/session_fakes.dart';

List<Session> _parse(List<Map<String, dynamic>> js) =>
    SessionList.fromJson(listJson(js)).sessions;

void main() {
  test('parses every field; unknown tags and marks fall back', () {
    final s = Session.fromJson(
      sessionJson(id: 'abcd1234-0000-4000-8000-000000000001', mark: 'manual'),
    );
    expect(s.status, SessionStatus.needsAction);
    expect(s.mark, SessionMark.manual);
    expect(s.cwd, '/home/u/src/demo');
    expect(s.lastTs, isNotNull);
    expect(s.resumeCommand, contains('--resume'));
    final odd = Session.fromJson({'status': 'weird', 'mark': 'x'});
    expect(odd.status, SessionStatus.untagged);
    expect(odd.mark, SessionMark.open);
    expect(odd.group, 2);
    expect(odd.lastTs, isNull);
    expect(
      Session.fromJson({'id': 'abcd1234-ffff', 'title': ''}).shownTitle,
      'abcd1234',
    );
    expect(SessionList.fromJson(const {}).sessions, isEmpty);
    expect(SessionStatus.continuing.wire, 'continuing');
    expect(SessionStatus.of('needs_action'), SessionStatus.needsAction);
    expect([for (final m in SessionMark.values) m.rank], [0, 1, 2]);
  });

  test('done rows hide unless asked for, by switch, mark or own status', () {
    final all = _parse([
      sessionJson(title: 'open'),
      sessionJson(title: 'tagged', status: 'done', done: true, mark: 'tag'),
      sessionJson(title: 'cont', status: 'continuing', done: true, mark: 'tag'),
      sessionJson(title: 'hand', status: 'running', done: true, mark: 'manual'),
    ]);
    List<String> titles(SessionQuery q) => [
      for (final s in visibleSessions(all, q, sessionsNow)) s.title,
    ];
    expect(titles(const SessionQuery()), ['open']);
    expect(titles(const SessionQuery(showDone: true)), hasLength(4));
    expect(titles(const SessionQuery(mark: SessionMark.manual)), ['hand']);
    expect(titles(const SessionQuery(mark: SessionMark.tag)), [
      'tagged',
      'cont',
    ]);
    expect(titles(const SessionQuery(mark: SessionMark.open)), ['open']);
    expect(titles(const SessionQuery(statuses: {SessionStatus.continuing})), [
      'cont',
    ]);
    expect(titles(const SessionQuery(statuses: {SessionStatus.running})), []);
  });

  test('project, idle days and fuzzy search narrow the rows', () {
    final all = _parse([
      sessionJson(title: 'alpha', project: 'one'),
      sessionJson(title: 'beta', project: 'two', idle: const Duration(days: 3)),
      sessionJson(title: 'gamma', project: 'two', idle: null),
    ]);
    List<String> titles(SessionQuery q) => [
      for (final s in visibleSessions(all, q, sessionsNow)) s.title,
    ];
    expect(titles(const SessionQuery(project: 'two')), ['beta', 'gamma']);
    expect(titles(const SessionQuery(older: 2)), ['beta']);
    expect(titles(const SessionQuery(q: 'bet  two')), ['beta']);
    expect(titles(const SessionQuery(q: 'needs action')), hasLength(3));
    expect(titles(const SessionQuery(q: 'gmama')), ['gamma']);
    expect(titles(const SessionQuery(q: 'xqzwxqzw')), isNotEmpty);
  });

  test('sort cycles ascending, descending, off; ties keep server order', () {
    final all = _parse([
      sessionJson(title: 'b', project: 'p2', group: 1, mark: 'open'),
      sessionJson(title: 'a', project: 'p1', idle: null, group: 0),
      sessionJson(
        title: 'c',
        project: 'p1',
        idle: const Duration(days: 1),
        group: 1,
      ),
    ]);
    List<String> titles(SessionQuery q) => [
      for (final s in visibleSessions(all, q, sessionsNow)) s.title,
    ];
    var q = const SessionQuery().cycled(SessionSort.title);
    expect((q.sort, q.desc), (SessionSort.title, false));
    expect(titles(q), ['a', 'b', 'c']);
    q = q.cycled(SessionSort.title);
    expect(titles(q), ['c', 'b', 'a']);
    q = q.cycled(SessionSort.title);
    expect(q.sort, isNull);
    expect(titles(q), ['b', 'a', 'c']);
    expect(titles(q.cycled(SessionSort.age)), ['b', 'c', 'a']);
    expect(titles(q.cycled(SessionSort.project)), ['a', 'c', 'b']);
    expect(titles(q.cycled(SessionSort.group)), ['a', 'b', 'c']);
    expect(titles(q.cycled(SessionSort.mark)), ['b', 'a', 'c']);
  });

  test('query copies, reset flags and emptiness', () {
    const q = SessionQuery();
    expect(q.isEmpty, isTrue);
    final full = q.copyWith(
      q: 'x',
      statuses: {SessionStatus.done},
      project: 'p',
      older: 3,
      mark: SessionMark.tag,
      showDone: true,
    );
    expect(full.isEmpty, isFalse);
    expect(full.copyWith().older, 3);
    final cleared = full.copyWith(clearOlder: true, clearMark: true);
    expect((cleared.older, cleared.mark, cleared.q), (null, null, 'x'));
    expect(q.cycled(SessionSort.age).isEmpty, isFalse);
  });

  test('counts, projects and compact ages', () {
    final all = _parse([
      sessionJson(project: 'b'),
      sessionJson(
        project: 'a',
        status: 'running',
        idle: const Duration(hours: 3),
      ),
      sessionJson(project: 'a', idle: const Duration(days: 12)),
      sessionJson(project: 'a', idle: null),
    ]);
    final counts = statusCounts(all);
    expect(counts[SessionStatus.needsAction], 3);
    expect(counts[SessionStatus.running], 1);
    expect(counts[SessionStatus.done], 0);
    expect(projectsOf(all, ''), ['a', 'b']);
    expect(projectsOf(all, 'gone'), ['a', 'b', 'gone']);
    expect(
      [for (final s in all) ageLabel(s, sessionsNow)],
      ['5m', '3h', '12d', ''],
    );
  });

  test('the talk fields: continuation, send gate, turn, waiting', () {
    final s = Session.fromJson(
      sessionJson(
        title: 'root title',
        name: 'cont-auto-65613891',
        continues: {'id': 'r', 'title': 'root title'},
        continuedBy: {'id': 'n', 'title': 'next'},
        sendOk: false,
        sendReason: 'it runs in Terminator on the PC: type there',
        turn: {
          'state': 'failed',
          'reason': 'Prompt is too long',
          'origin': 'phone',
          'started': 1,
          'ended': 2,
        },
        waiting: true,
      ),
    );
    expect(s.shownTitle, 'root title');
    expect(s.name, 'cont-auto-65613891');
    expect(s.continues, (id: 'r', title: 'root title'));
    expect(s.continuedBy?.id, 'n');
    expect(s.model, 'claude-opus-5-5');
    expect(s.sendOk, isFalse);
    expect(s.sendReason, 'it runs in Terminator on the PC: type there');
    expect(s.turnFailed, isTrue);
    expect(s.turn?.reason, 'Prompt is too long');
    expect(s.turnRuns, isFalse);
    expect(s.waiting, isTrue);
    // RTDB drops nulls: a plain hand session has none of them.
    final plain = Session.fromJson(const {'id': 'x'});
    expect(plain.continues, isNull);
    expect(plain.turn, isNull);
    expect(plain.sendOk, isFalse);
    expect(plain.sendReason, '');
    expect(
      Session.fromJson(sessionJson(stopOk: true, turn: null)).turnRuns,
      isTrue,
    );
    // Its own claude busy (a pane takes send typed in): the sheet reads on.
    final busy = Session.fromJson(sessionJson(status: 'running'));
    expect((busy.turnRuns, busy.works), (false, true));
    expect(s.works, isFalse);
    expect(TurnState.of('odd'), TurnState.ended);
    // The cont-auto name is searchable.
    final all = _parse([sessionJson(title: 'a', name: 'cont-auto-77')]);
    expect(
      visibleSessions(all, const SessionQuery(q: 'cont-auto'), sessionsNow),
      hasLength(1),
    );
  });

  test('a running turn counts its tools since the last prompt', () {
    List<TranscriptEntry> read(List<Json> rows) =>
        rows.map(TranscriptEntry.fromJson).toList();
    final rows = [
      entryJson('tool', id: 't0', name: 'Read', output: 'x'),
      entryJson('prompt', text: 'go'),
      entryJson('tool', id: 't1', name: 'Edit', output: 'ok'),
      entryJson('reply', text: 'now the tests'),
      entryJson('tool', id: 't2', name: 'Bash'),
    ];
    final since = DateTime.utc(2026, 12, 8, 10);
    expect(turnSteps(read(rows)), (
      steps: 2,
      tool: 'Bash',
      since: since,
      whole: true,
    ));
    expect(turnSteps(read(rows.sublist(2, 4))), (
      steps: 1,
      tool: null,
      since: since,
      whole: false,
    ));
    expect(turnSteps(const []).steps, 0);
  });

  test('a transcript page parses; a result fills its tool row', () {
    final page = TranscriptPage.fromJson(
      pageJson(
        'x',
        [
          entryJson('prompt', text: 'hi'),
          entryJson('tool', id: 't1', name: 'Bash', text: 'ls', input: '{}'),
          entryJson('reply', text: 'done'),
        ],
        more: true,
        running: true,
      ),
    );
    expect(page.entries.map((e) => e.kind), [
      EntryKind.prompt,
      EntryKind.tool,
      EntryKind.reply,
    ]);
    expect(page.more && page.running, isTrue);
    expect(TranscriptPage.fromJson(const {}).entries, isEmpty);
    final result = TranscriptEntry.fromJson(
      entryJson('result', id: 't1', output: 'a.txt', cut: true),
    );
    final orphan = TranscriptEntry.fromJson(
      entryJson('result', id: 'gone', output: 'x'),
    );
    final folded = foldEntries(page.entries, [result, orphan]);
    expect(folded, hasLength(3));
    expect(folded[1].output, 'a.txt');
    expect(folded[1].cut, isTrue);
    expect(folded[1].input, '{}');
    expect(EntryKind.of('weird'), EntryKind.reply);
  });
}

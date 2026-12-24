import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/issues.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/issues/issues_page.dart';

import '../support/fakes.dart';

const _log = '''
{"ts": 100, "child": "one", "phase": "plan", "model": "qwen", "symptom": "no diff", "action": "asked again", "fixed": true}

{"ts": 200, "child": "two", "phase": "code", "model": null, "symptom": "red tests"}
not json
{"ts": 200, "child": "two", "phase": "code", "symptom": "later line"}
''';

Finder _key(String k) => find.byKey(Key(k));

Future<FakeRelay> _open(WidgetTester tester, RelayOutcome out) async {
  final relay = FakeRelay()..outcomes['task_issues'] = out;
  await tester.pumpWidget(
    MaterialApp(
      home: Builder(
        builder: (context) => IconButton(
          onPressed: () => openIssuesPage(context, relay, 'T1'),
          icon: const Icon(Icons.add),
        ),
      ),
    ),
  );
  await tester.tap(find.byIcon(Icons.add));
  await tester.pump();
  await tester.pump(const Duration(seconds: 1));
  return relay;
}

void main() {
  test('a log parses line by line and sorts newest first', () {
    final issues = parseLog(_log);
    expect([for (final i in issues) i.line], [1, 3, 4, 5]);
    expect(issues[2].state, IssueState.raw);
    List<int> lines(IssueQuery q) => [for (final i in q.apply(issues)) i.line];
    const all = IssueQuery();
    expect(lines(all), [5, 3, 1, 4]);
    expect(lines(all.flip()), [4, 1, 3, 5]);
    expect(lines(all.withState(IssueState.open)), [5, 3]);
    expect(lines(all.find('AGAIN qwen')), [1]);
    expect(lines(all.find('agian qwen')), [1]);
    expect(lines(all.find('xqzwxqzw')), isNotEmpty);
    final picked = all.pick(IssueKey.repo, 'two').pick(IssueKey.phase, 'code');
    expect(lines(picked), [5, 3]);
    expect(lines(picked.pick(IssueKey.repo, 'one')), isEmpty);
    expect(lines(picked.pick(IssueKey.repo, null)), [5, 3]);
    expect(tally(issues, IssueKey.repo), [('two', 2), ('one', 1)]);
    expect(tally(issues, IssueKey.model), [('qwen', 1)]);
    expect(tally(parseLog('$_log$_log'), IssueKey.repo).first.$2, 4);
  });

  testWidgets('the page filters, searches and reads again', (tester) async {
    final relay = await _open(tester, const RelayOk({'text': _log}));
    expect(relay.sent.single.$2, {'card': 'T1'});
    expect(_key('issue-4'), findsOneWidget);
    await tester.tap(_key('issues-fixed'));
    await tester.pump();
    expect(_key('issue-4'), findsNothing);
    expect(find.text('asked again'), findsOneWidget);
    await tester.tap(_key('issues-all'));
    await tester.tap(_key('issues-order'));
    await tester.enterText(_key('issues-search'), 'red');
    await tester.pump();
    expect(_key('issue-1'), findsNothing);
    expect(_key('issue-3'), findsOneWidget);
    await tester.enterText(_key('issues-search'), '');
    await tester.tap(_key('issues-pick-repo'));
    await tester.pump();
    await tester.pump(const Duration(seconds: 1));
    await tester.tap(find.text('one  1'));
    await tester.pump(const Duration(seconds: 1));
    expect(_key('issue-3'), findsNothing);
    expect(_key('issue-1'), findsOneWidget);
    await tester.pump(kIssuesPoll);
    expect(relay.sent.length, greaterThan(1));
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('an empty log and a refusal show their glyph', (tester) async {
    await _open(tester, const RelayOk({'text': ''}));
    expect(_key('issues-none'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
    await _open(tester, const RelayFailed(code: 'not_found', error: 'no T1'));
    expect(_key('issues-failed'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });
}

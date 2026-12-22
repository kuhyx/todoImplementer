import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:todo_implementer/site/site_flow.dart';
import 'package:todo_implementer/site/site_relay.dart';

void main() {
  test('a card goes through the six steps on pasted replies', () async {
    SharedPreferences.setMockInitialValues({});
    final relay = await SiteRelay.open();
    await relay.send('new_task', {
      'args': {'title': 'Add a button'},
    });
    final n = relay.notes.last;
    await relay.send('task_start', {'card': n.id});
    expect(n.stage, 'spec');
    expect(applyReply(n, 'hello'), isNotNull);
    expect(applyReply(n, '❓ **Q1** - **Color**: which?\n➡️ red\nQ:'), isNull);
    expect(applyAnswers(n, {}), isNotNull);
    expect(applyAnswers(n, {'Q1': 'red'}), isNull);
    expect(promptFor(n), contains('Color: red'));
    expect(
      applyReply(n, '## Acceptance criteria\nC1. I click, I see red\nD:'),
      isNull,
    );
    expect(applyReply(n, 'C1: done saw it\nD:'), isNull);
    expect(applyReply(n, '- [ ] C1: clicked -> nothing'), isNull);
    expect(n.stage, 'implement');
    expect(promptFor(n), contains('Fix stage'));
    expect(applyReply(n, 'C1: done fixed'), isNull);
    expect(applyReply(n, '- [x] C1: clicked -> red'), isNull);
    applyChecks(n, passed: true, output: 'ok');
    await relay.send('task_ship', {'card': n.id});
    expect(n.stage, 'shipped');
    final again = await SiteRelay.open();
    expect(again.note(n.id)?.stage, 'shipped');
  });

  test('the sample fills every column; a done line skips spec', () async {
    SharedPreferences.setMockInitialValues({});
    final relay = await SiteRelay.open();
    expect(relay.board.columns.map((c) => c.count), everyElement(isPositive));
    final n = relay.note('s2')!..restart();
    expect(n.stage, 'plan');
  });
}

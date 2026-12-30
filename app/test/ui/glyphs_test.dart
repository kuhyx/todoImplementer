import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/board_view.dart';
import 'package:todo_implementer/ui/board/card_tile.dart' show cardStatusIcon;
import 'package:todo_implementer/ui/board/glyphs.dart';
import 'package:todo_implementer/ui/sessions/new_session_sheet.dart'
    show kModelChoices;
import 'package:todo_implementer/ui/sessions/session_glyphs.dart'
    show modelLabel;

void main() {
  _finishedIsNoDoneCheck();
  _anyFamilyIdHasItsLabel();
  test('every server id has its own glyph, unknown ids a fallback', () {
    const actions = [
      'start',
      'spec-answers',
      'spec-ok',
      'send',
      'ship',
      'cancel',
      'lesson-approve',
      'copy-resume',
      'open-file',
      'open-folder',
      'go',
      'copy-fix',
      'rerun',
      'allow',
      'deny',
      'wont',
      'done-manually',
      'done-when',
      'model',
    ];
    expect(actions.map(actionIcon).toSet(), hasLength(actions.length));
    expect(actionIcon('x'), Icons.help_outline);
    expect(columnIds.map(columnIcon).toSet(), hasLength(columnIds.length));
    expect(columnIcon('x'), Icons.view_column_outlined);
    expect(BoardSort.values.map(sortIcon).toSet(), hasLength(5));
    const needs = ['questions', 'criteria', 'action', 'auto', 'phone'];
    expect([...needs, 'permission', 'x'].map(needsIcon).toSet(), hasLength(7));
    const codes = [
      'disabled',
      'offline',
      'upstream_unavailable',
      'rate_limited',
      'expired',
      'gave_up',
      'unsealed',
      'forbidden',
      'not_found',
      'conflict',
      'internal',
    ];
    expect(codes.map(codeIcon).toSet(), hasLength(8));
    const statuses = ['needs_you', 'working', 'paused_limit', 'backlog'];
    expect(statuses.map(statusColor).toSet(), hasLength(4));
  });
}

void _finishedIsNoDoneCheck() {
  test('[1a0b134a] a session that says done shows its flag, not the Done '
      'check', () {
    expect(cardStatusIcon('finished'), Icons.flag_outlined);
    expect(cardStatusIcon('done'), Icons.check_circle_outline);
    expect(cardStatusIcon('done_manually'), Icons.done_all);
    expect(cardStatusIcon('finished'), isNot(cardStatusIcon('done')));
  });
}

void _anyFamilyIdHasItsLabel() {
  test('[21b9c44a] any family id is labelled as the server labels it', () {
    expect(modelLabel('claude-opus-5-6'), 'Opus 5.6');
    expect(modelLabel('claude-sonnet-5-7'), 'Sonnet 5.7');
    expect(modelLabel('claude-haiku-6'), 'Haiku 6');
    expect(modelLabel('claude-sonnet-5-6-20261201'), 'Sonnet 5.6');
    expect(modelLabel('gpt-5'), 'gpt-5');
    for (final c in kModelChoices) {
      expect(modelLabel(c.id), c.label);
    }
  });
}

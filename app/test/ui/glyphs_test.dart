import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/board_view.dart';
import 'package:todo_implementer/ui/board/card_tile.dart' show cardStatusIcon;
import 'package:todo_implementer/ui/board/glyphs.dart';

void main() {
  _finishedIsNoDoneCheck();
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
      'go',
      'copy-fix',
      'rerun',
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
    expect(cardStatusIcon('finished'), isNot(cardStatusIcon('done')));
  });
}

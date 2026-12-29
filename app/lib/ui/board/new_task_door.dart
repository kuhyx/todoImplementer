/// The board's way into the new task form, for its + and for a share, and
/// the word after a send: where the task went. A repo has one card, so a task
/// for a repo at work joins that card and no new one shows (kuhy, 2026-12-29:
/// "when I tried to find them I failed").
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/sent_tasks.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/share_in.dart';
import 'package:todo_implementer/ui/board/new_task_sheet.dart';

/// Opens the form over the board, one at a time.
class NewTaskDoor {
  /// A door of the page [context] belongs to; [board] is the board as last
  /// read, [openCard] shows a card's sheet.
  new({
    required this.context,
    required this.relay,
    required this.shares,
    required this.board,
    required this.onError,
    required this.openCard,
  });

  /// The board page's.
  final BuildContext context;

  /// The link to the PC.
  final BoardRelay relay;

  /// What other apps share.
  final ShareIn? shares;

  /// The board as last read; null before the first one.
  final Board? Function() board;

  /// Records a refusal.
  final void Function(RelayFailed failure) onError;

  /// Shows a card's sheet.
  final void Function(TaskCard card) openCard;

  /// Whether the form is open: it takes a share by itself.
  bool _open = false;

  /// Opens the form with [repo] picked.
  ///
  /// The whole screen (T2349): a pushed full-screen route, not a half sheet.
  Future<void> open({String? repo}) async {
    _open = true;
    final sent = await Navigator.of(context).push(
      MaterialPageRoute<SentTasks>(
        fullscreenDialog: true,
        builder: (_) => NewTaskSheet(
          repos: board()?.repos ?? const [],
          relay: relay,
          onError: onError,
          repo: repo,
          shares: shares,
        ),
      ),
    );
    _open = false;
    if (!context.mounted) return;
    if (sent != null) _say(sent);
    shared();
  }

  /// Opens the form for a share, once the board (its repos) is there; over a
  /// sheet that is open, which is there again after the form. No repo of the
  /// board is picked: a share goes to the last used one.
  void shared() {
    if (!context.mounted || _open || board() == null) return;
    if (shares?.waits ?? false) unawaited(open());
  }

  void _say(SentTasks sent) {
    final card = sent.cards.length == 1 ? sent.cards.single : null;
    showToast(
      context,
      sent.words,
      action: card == null
          ? null
          : (label: 'Open', onPressed: () => _show(card)),
    );
  }

  /// The card as the board has it now; a new one may not be on it yet.
  void _show(TaskCard sent) {
    if (!context.mounted) return;
    final now = board()?.tasks.where((t) => t.id == sent.id).firstOrNull;
    openCard(now ?? sent);
  }
}

/// Open and Open folder for the file a session made (7fedabfb-2): it ended
/// with "Open ~/Downloads/navy-ships-3d.html in your browser", and he typed
/// `cd Dow` and `ls` three times to get there. The PC page only: the phone
/// has no screen of the PC to open it on. The server opens the path it saved
/// itself; the page only says which card or session.
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:flutter/semantics.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/ui/board/card_kinds.dart';
import 'package:todo_implementer/ui/board/glyphs.dart';
import 'package:todo_implementer/ui/shade.dart';

/// A file on the PC, and how to ask for it.
@immutable
class MadeFile {
  /// Creates it.
  const new({required this.path, required this.ask, this.reason});

  /// The file [card]'s session made; null without one, or on the phone.
  static MadeFile? ofCard(BoardRelay? relay, TaskCard card) {
    final open = card.actions.where((a) => a.id == 'open-file').firstOrNull;
    final path = open?.value;
    if (relay is! PcRelay || open == null || path == null) return null;
    return MadeFile(
      path: path,
      reason: open.enabled ? null : open.reason ?? '',
      ask: ({required folder}) => relay.send(
        kindOf(folder ? 'open-folder' : 'open-file'),
        {'card': card.id, 'args': const <String, dynamic>{}},
      ),
    );
  }

  /// The file his own [session] made.
  static MadeFile? ofSession(BoardRelay? relay, BoardSession session) {
    final path = session.file;
    if (relay is! PcRelay || path == null) return null;
    return MadeFile(
      path: path,
      ask: ({required folder}) async => _said(
        await relay.send('session_open', {
          'args': {'id': session.id, 'what': folder ? 'folder' : 'file'},
        }),
      ),
    );
  }

  /// A session route refuses with `ok: false` in a 200 body.
  static RelayOutcome _said(RelayOutcome out) => switch (out) {
    RelayOk(:final data) when data['ok'] == false => RelayFailed(
      code: 'disabled',
      error: str(data, 'summary', 'unopened'),
    ),
    _ => out,
  };

  /// Its full path on the PC.
  final String path;

  /// Asks the server to open it, or its folder.
  final Future<RelayOutcome> Function({required bool folder}) ask;

  /// Why it does not open now; null when it does.
  final String? reason;

  /// Its name without the folder.
  String get name => path.substring(path.lastIndexOf('/') + 1);

  /// Both taps for a screen reader, on a tile that is one button to it.
  Map<CustomSemanticsAction, VoidCallback> get spoken => {
    if (reason == null) ...{
      CustomSemanticsAction(label: 'Open $name'): () =>
          unawaited(ask(folder: false)),
      const CustomSemanticsAction(label: 'Open folder'): () =>
          unawaited(ask(folder: true)),
    },
  };
}

/// The two buttons of [file]; [small] is two bare glyphs for a tile's row.
class FileButtons extends StatefulWidget {
  /// Creates the buttons.
  const new({required this.file, this.small = false, this.onError, super.key});

  /// What they open.
  final MadeFile file;

  /// On a tile.
  final bool small;

  /// Told of a refusal, for the copy-errors action.
  final void Function(RelayFailed failure)? onError;

  @override
  State<FileButtons> createState() => _FileButtonsState();
}

class _FileButtonsState extends State<FileButtons> {
  RelayFailed? _failure;

  /// The folder's button was the one tapped last.
  bool _folder = false;
  bool _busy = false;

  Future<void> _open({required bool folder}) async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _folder = folder;
      _failure = null;
    });
    final out = await widget.file.ask(folder: folder);
    if (out is RelayFailed) widget.onError?.call(out);
    if (!mounted) return;
    setState(() {
      _busy = false;
      _failure = out is RelayFailed ? out : null;
    });
  }

  @override
  Widget build(BuildContext context) {
    final MadeFile(:name, :reason) = widget.file;
    final failure = _failure;
    final file = reason == null ? 'open $name' : '$name: $reason';
    final folder = reason == null ? 'folder' : 'folder: $reason';
    final onFile = reason == null ? () => _open(folder: false) : null;
    final onFolder = reason == null ? () => _open(folder: true) : null;
    if (widget.small) {
      return Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          _glyph('open-file', file, onFile, _folder ? null : failure),
          _glyph('open-folder', folder, onFolder, _folder ? failure : null),
        ],
      );
    }
    final failed = failure == null
        ? null
        : failureGlyph(failure, key: const Key('file-failure'));
    return Row(
      children: [
        Flexible(
          child: Tooltip(
            message: file,
            child: TextButton.icon(
              key: const ValueKey('action-open-file'),
              onPressed: onFile,
              icon: Icon(actionIcon('open-file')),
              label: Text(
                'Open $name',
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
              ),
            ),
          ),
        ),
        IconButton(
          key: const ValueKey('action-open-folder'),
          tooltip: folder,
          onPressed: onFolder,
          icon: Icon(actionIcon('open-folder')),
        ),
        ?failed,
      ],
    );
  }

  /// One tile glyph. Its height is the row's own: the page's first picture
  /// draws the tile without it (`still.py`). A refusal turns it red and is its
  /// tooltip: a narrow tile has no room for one glyph more.
  Widget _glyph(
    String id,
    String says,
    VoidCallback? onTap,
    RelayFailed? failed,
  ) => Tooltip(
    message: failed?.error ?? says,
    child: AppTap(
      key: ValueKey('tile-$id'),
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: AppSpacing.xs),
        child: Icon(
          actionIcon(id),
          key: failed == null ? null : const Key('file-failure'),
          size: AppTextSize.body,
          color: switch (failed) {
            _? => context.tone(Tone.danger),
            null when onTap == null => context.shade(AppPalette.lineDark),
            null => context.tone(Tone.info),
          },
        ),
      ),
    ),
  );
}

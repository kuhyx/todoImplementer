/// The new-session page (full screen, as the add-task page): one repo from
/// the add-task page's [RepoChooser], the model from its [ModelPicker] (set
/// to the board's default), one prompt box and the image strip. Sent as
/// `session_new`: the PC starts the session in the repo's own checkout. With
/// no network it waits in the outbox and goes out once on the next sync.
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/board.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/sessions_feed.dart';
import 'package:todo_implementer/ui/back_room.dart';
import 'package:todo_implementer/ui/board/image_attach.dart';
import 'package:todo_implementer/ui/board/image_strip.dart';
import 'package:todo_implementer/ui/board/model_picker.dart';
import 'package:todo_implementer/ui/board/new_task_draft.dart';
import 'package:todo_implementer/ui/board/repo_chooser.dart';
import 'package:todo_implementer/ui/load_progress.dart';
import 'package:todo_implementer/ui/pc_input.dart';
import 'package:todo_implementer/ui/sessions/session_glyphs.dart';
import 'package:todo_implementer/ui/sessions/session_sheet.dart';

/// The model choices when the board offers no card's picker yet (the
/// server's built-in `modelfeed.BUILTIN`, Sonnet the default as
/// `modelpick.default_model`). The board's own list names the newest of each
/// family; an older id here still runs its family's newest on the server.
const List<({String id, String label, bool isDefault})> kModelChoices = [
  (id: 'claude-fable-5-2', label: 'Fable 5.2', isDefault: false),
  (id: 'claude-opus-5-6', label: 'Opus 5.6', isDefault: false),
  (id: 'claude-sonnet-5-6', label: 'Sonnet 5.6', isDefault: true),
  (id: 'claude-haiku-5-5', label: 'Haiku 5.5', isDefault: false),
];

/// The model choices of [board]: any card's `model` picker (the same list
/// on every card), else [kModelChoices].
List<({String id, String label, bool isDefault})> modelChoices(Board? board) {
  for (final t in board?.tasks ?? const <TaskCard>[]) {
    for (final a in t.actions) {
      if (a.id == 'model' && a.choices.isNotEmpty) return a.choices;
    }
  }
  return kModelChoices;
}

/// The page body.
class NewSessionSheet extends StatefulWidget {
  /// Creates the page.
  const new({required this.relay, required this.call, super.key});

  /// The board (repos and models) comes from it.
  final BoardRelay relay;

  /// Sends `session_new` (the sessions page records a refusal).
  final SessionCall call;

  @override
  State<NewSessionSheet> createState() => _NewSessionSheetState();
}

class _NewSessionSheetState extends State<NewSessionSheet> {
  final _text = TextEditingController();
  late final _images = ImageAttach(_text);
  late final _draft = DraftKeeper.message('new-session', _text, _images);
  StreamSubscription<Board>? _boards;
  Board? _board;
  String? _repo;
  String? _model;
  bool _open = true;
  LoadSteps? _load;
  SessionOutcome? _outcome;

  @override
  void initState() {
    super.initState();
    _boards = widget.relay.boards().listen((b) => setState(() => _board = b));
    unawaited(_draft.start((d) => setState(() => _text.text = d.text)));
  }

  @override
  void dispose() {
    unawaited(_boards?.cancel());
    _draft.dispose(); // what was not sent stays for the next open
    _images.dispose();
    _text.dispose();
    super.dispose();
  }

  String get _picked {
    final choices = modelChoices(_board);
    return _model ??
        choices.where((c) => c.isDefault).firstOrNull?.id ??
        choices.first.id;
  }

  Future<void> _submit() async {
    final repo = _repo;
    final text = _text.text.trim();
    if (repo == null || text.isEmpty) {
      return await HapticFeedback.heavyImpact();
    }
    final load = LoadSteps();
    setState(() {
      _load = load;
      _outcome = null;
    });
    final out = await load.run(
      () => widget.call(
        kSessionNew,
        newBody(repo, _picked, text, _images.inline()),
      ),
    );
    final gone = out.kind == OutcomeKind.ok || out.kind == OutcomeKind.queued;
    if (gone) await _draft.finish();
    if (!mounted) return;
    setState(() {
      _load = null;
      _outcome = out;
    });
    if (gone) await Navigator.of(context).maybePop();
  }

  Widget _send(bool ok) => Row(
    mainAxisSize: MainAxisSize.min,
    children: [
      if (_outcome case final o?) outcomeGlyph(o, key: const Key('ns-outcome')),
      IconButton.filled(
        key: const Key('ns-send'),
        onPressed: ok ? _submit : null,
        icon: switch (_load) {
          final load? => LoadMark(load),
          null => Icon(Icons.send, semanticLabel: spoken['new']),
        },
      ),
      backRoom(),
    ],
  );

  @override
  Widget build(BuildContext context) {
    final repo = _repo;
    final ok = repo != null && _text.text.trim().isNotEmpty && _load == null;
    final choices = modelChoices(_board);
    return AppPage(
      name: 'new session',
      body: SafeArea(
        top: false,
        minimum: const EdgeInsets.fromLTRB(
          AppSpacing.md,
          0,
          AppSpacing.md,
          AppSpacing.sm,
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            RepoChooser(
              key: const Key('ns-repos'),
              single: true,
              repos: _board?.repos ?? const [],
              open: _open,
              scope: repo == null ? null : RepoScope.some,
              picked: {?repo},
              onScope: (_) {},
              onToggle: (r) => setState(() {
                _repo = _repo == r ? null : r;
                if (_repo != null) _open = false;
              }),
              onFold: () => setState(() => _open = false),
              onOpen: () => setState(() => _open = true),
            ),
            const SizedBox(height: AppSpacing.sm),
            ModelPicker(
              key: const Key('ns-model'),
              action: CardAction(
                id: 'model',
                label: spoken['model'] ?? 'model',
                enabled: true,
                value: _picked,
                choices: choices,
              ),
              onPick: (id) async {
                setState(() => _model = id);
                return true;
              },
            ),
            const SizedBox(height: AppSpacing.sm),
            Expanded(
              child: CtrlEnter(
                onSend: ok ? _submit : null,
                child: TextField(
                  key: const Key('ns-text'),
                  controller: _text,
                  contentInsertionConfiguration: _images.paste,
                  onChanged: (_) => setState(() {}),
                  expands: true,
                  maxLines: null,
                  textAlignVertical: TextAlignVertical.top,
                  decoration: const InputDecoration(
                    prefixIcon: Icon(Icons.terminal, semanticLabel: 'Prompt'),
                  ),
                ),
              ),
            ),
            if (_load case final load?)
              LoadProgress(load, spoken: 'the session'),
            ImageStrip(attach: _images, prefix: 'ns', trailing: _send(ok)),
          ],
        ),
      ),
    );
  }
}

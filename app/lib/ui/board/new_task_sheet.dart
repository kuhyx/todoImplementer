/// The add-task page (full screen, T2349): where it goes ([RepoChooser]:
/// none, all or some repos, folded once picked, T2351), one text box whose
/// first line is the title (no title field, T2350), and one row with the
/// image buttons, the attached images and the send button (T2352). Sent as
/// one `new_task`: for the picked repos together, or with none for none or all.
/// The box takes images (T2334): `[Image #N]` tags in the text, the bytes
/// in `images`.
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/sent_tasks.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/share_in.dart';
import 'package:todo_implementer/ui/back_room.dart';
import 'package:todo_implementer/ui/board/glyphs.dart';
import 'package:todo_implementer/ui/board/image_attach.dart';
import 'package:todo_implementer/ui/board/image_strip.dart';
import 'package:todo_implementer/ui/board/last_repo.dart';
import 'package:todo_implementer/site/site_app.dart';
import 'package:todo_implementer/ui/board/new_task_draft.dart';
import 'package:todo_implementer/ui/board/new_task_text.dart';
import 'package:todo_implementer/ui/board/repo_chooser.dart';
import 'package:todo_implementer/ui/load_progress.dart';
import 'package:todo_implementer/ui/pc_input.dart';

export 'package:todo_implementer/ui/board/new_task_text.dart';

/// The page body.
class NewTaskSheet extends StatefulWidget {
  /// Creates the page.
  const new({
    required this.repos,
    required this.relay,
    required this.onError,
    this.repo,
    this.shares,
    super.key,
  });

  /// The board's repos (the chooser's chips and "all").
  final List<String> repos;

  /// Where the requests go.
  final BoardRelay relay;

  /// Records a refusal.
  final void Function(RelayFailed failure) onError;

  /// Preselected repo (the board's repo filter): counts as picked.
  final String? repo;

  /// What other apps share: the page takes it into its box, also while open.
  final ShareIn? shares;

  @override
  State<NewTaskSheet> createState() => _NewTaskSheetState();
}

class _NewTaskSheetState extends State<NewTaskSheet> {
  final _body = TextEditingController();
  final _focus = FocusNode();
  late final _images = ImageAttach(_body);
  late RepoScope? _scope = widget.repo == null ? null : RepoScope.some;
  late final Set<String> _picked = {?widget.repo};
  late bool _open = widget.repo == null;
  LoadSteps? _load;
  RelayFailed? _failure;
  late final _draft = DraftKeeper(
    _body,
    _images,
    () => NewTaskDraft(
      text: _body.text,
      scope: _scope,
      picked: [..._picked],
      open: _open,
    ),
  );

  @override
  void initState() {
    super.initState();
    unawaited(_start());
  }

  Future<void> _start() async {
    // A refused send, a close or a killed app left this draft (T2493).
    await _draft.start(
      (d) => setState(() {
        _body.text = d.text;
        _scope = d.scope;
        _picked
          ..clear()
          ..addAll(d.picked);
        _open = d.open;
      }),
    );
    if (!mounted) return;
    widget.shares?.addListener(_takeShared);
    await _takeShared();
  }

  /// Adds what other apps shared after what the box holds, picks the last
  /// used repo when none is picked, and puts the cursor in the box. While a
  /// task is going out the share waits: for this page if the send is refused,
  /// else for the next one.
  Future<void> _takeShared() async {
    final shares = widget.shares;
    if (_load != null || shares == null || !shares.waits) return;
    final got = shares.take();
    for (final text in [for (final s in got) s.text.trim()]) {
      if (text.isEmpty) continue;
      final held = _body.text.trimRight();
      final all = held.isEmpty ? text : '$held\n$text';
      _body.value = TextEditingValue(
        text: all,
        selection: TextSelection.collapsed(offset: all.length),
      );
    }
    for (final (name, bytes) in [for (final s in got) ...s.files]) {
      await _images.addFile(bytes, name);
      if (!mounted) return;
    }
    if (got.any((s) => s.unread)) _images.refuse(ImageProblem.unavailable);
    final last = await lastRepo();
    if (!mounted) return;
    _pick(() {
      if (_scope != null || last == null || !widget.repos.contains(last)) {
        return; // the draw below still sees the new text
      }
      _scope = RepoScope.some;
      _picked.add(last);
      _open = false;
    });
    if (_focus.hasFocus) {
      // Android closed the keyboard when he left the app, and only a new
      // focus opens it again.
      _focus.unfocus();
      await WidgetsBinding.instance.endOfFrame;
      if (!mounted) return;
    }
    _focus.requestFocus();
  }

  /// Picks changed: [change] runs, then the draft keeps them.
  void _pick(VoidCallback change) {
    setState(change);
    _draft.keep();
  }

  @override
  void dispose() {
    widget.shares?.removeListener(_takeShared);
    _draft.dispose();
    _images.dispose();
    _body.dispose();
    _focus.dispose();
    super.dispose();
  }

  /// Whether he chose where it goes.
  bool get _chosen => switch (_scope) {
    RepoScope.none || RepoScope.all => true,
    RepoScope.some => _picked.isNotEmpty,
    null => false,
  };

  // The repos it is for. All is one cross-repo change: one note that triage
  // routes as all_repos (an umbrella), not N cards (kuhy, 2026-11-20).
  List<String> get _repos => _scope == RepoScope.some ? [..._picked] : const [];

  Future<void> _submit() async {
    // Each image, then the task.
    final load = LoadSteps(requests: _images.unsent + 1);
    setState(() {
      _load = load;
      _failure = null;
    });
    await load.run(_add);
    if (mounted) await _takeShared();
  }

  Future<void> _add() async {
    final (title, body) = splitNote(_body.text);
    final (images, failed) = await _images.upload(
      (kind, b) => widget.relay.send(kind, b),
    );
    if (!mounted) return;
    // One task whatever he picked; over several repos its session works in
    // and checks each of them (kuhy, 2027-01-01, 90e6bbdc-0).
    final repos = _repos;
    final out =
        failed ??
        await widget.relay.send('new_task', {
          'args': {
            if (repos.length == 1) 'repo': repos.single,
            if (repos.length > 1) 'repos': repos,
            'title': title,
            if (body.isNotEmpty) 'body': body,
            if (images.isNotEmpty) 'images': images,
          },
        });
    if (!mounted) return;
    if (out is RelayFailed) {
      // Nothing went out, so the text and picks stay.
      widget.onError(out);
      return setState(() {
        _load = null;
        _failure = out;
      });
    }
    if (repos.lastOrNull case final last?) unawaited(keepLastRepo(last));
    await _draft.finish();
    if (!mounted) return;
    await Navigator.of(context).maybePop(
      SentTasks(
        [if (out case RelayOk(:final data)) data],
        manual: title.startsWith(kManualTitle),
        picked: repos,
      ),
    );
  }

  Widget _send(bool ok) => Row(
    mainAxisSize: MainAxisSize.min,
    children: [
      if (_failure case final failure?)
        failureGlyph(failure, key: const Key('nt-failure')),
      IconButton.filled(
        key: const Key('nt-send'),
        onPressed: ok ? _submit : null,
        icon: switch (_load) {
          final load? => LoadMark(load),
          null => const Icon(Icons.add_task, semanticLabel: 'Add'),
        },
      ),
      backRoom(),
    ],
  );

  @override
  Widget build(BuildContext context) {
    final ok = newTaskValid(_body.text) && _chosen && _load == null;
    return AppPage(
      name: 'new task',
      // The send row stays above the navigation bar.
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
              repos: widget.repos,
              open: _open,
              scope: _scope,
              picked: _picked,
              onScope: (s) => _pick(() {
                _scope = s;
                _open = false;
              }),
              onToggle: (r) => _pick(() {
                if (_scope != RepoScope.some) _picked.clear();
                _scope = RepoScope.some;
                if (!_picked.remove(r)) _picked.add(r);
              }),
              onFold: () => _pick(() => _open = false),
              onOpen: () => _pick(() => _open = true),
            ),
            const SizedBox(height: AppSpacing.sm),
            Expanded(
              child: CtrlEnter(
                onSend: ok ? _submit : null,
                child: TextField(
                  key: const Key('nt-body'),
                  controller: _body,
                  focusNode: _focus,
                  contentInsertionConfiguration: _images.paste,
                  onChanged: (_) => setState(() {}),
                  onTap: () {
                    if (_open && _chosen) {
                      _pick(() => _open = false);
                    }
                  },
                  expands: true,
                  maxLines: null,
                  textAlignVertical: TextAlignVertical.top,
                  decoration: InputDecoration(
                    prefixIcon: const Icon(Icons.notes, semanticLabel: 'Task'),
                    errorText: noteTooBig(_body.text),
                  ),
                ),
              ),
            ),
            if (_failure case final failure?) failureWords(failure),
            // The demo's prompts are text: no pictures to attach there.
            if (_load case final load?) LoadProgress(load, spoken: 'the task'),
            if (siteApp)
              Align(alignment: Alignment.centerRight, child: _send(ok))
            else
              ImageStrip(attach: _images, prefix: 'nt', trailing: _send(ok)),
          ],
        ),
      ),
    );
  }
}

/// The add-task page (full screen, T2349): where it goes ([RepoChooser]:
/// none, all or some repos, folded once picked, T2351), one text box whose
/// first line is the title (no title field, T2350), and one row with the
/// image buttons, the attached images and the send button (T2352). Sent as
/// `new_task`: one per picked repo, or one with no repo for none or all.
/// The box takes images (T2334): `[Image #N]` tags in the text, the bytes
/// in `images`.
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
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

  /// What the PC said to each task sent from this page.
  final List<Json> _answers = [];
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

  // The repos still to send to; [null] means one repo-less note.
  List<String?> _targets() => switch (_scope) {
    // All is one cross-repo change: one note that triage routes as
    // all_repos (an umbrella), not N unrelated cards (kuhy, 2026-11-20).
    RepoScope.none || RepoScope.all => const [null],
    RepoScope.some => [..._picked],
    null => const [],
  };

  Future<void> _submit() async {
    // Each image, then the task in each repo.
    final load = LoadSteps(requests: _images.unsent + _targets().length);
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
    // Repos the PC takes no task for (deleted ones): the others still get it.
    final refused = <String, RelayFailed>{};
    for (final repo in failed == null ? _targets() : const <String?>[]) {
      final out = await widget.relay.send('new_task', {
        'args': {
          'repo': ?repo,
          'title': title,
          if (body.isNotEmpty) 'body': body,
          if (images.isNotEmpty) 'images': images,
        },
      });
      if (!mounted) return;
      if (out is RelayFailed && out.code == 'bad_request' && repo != null) {
        refused[repo] = out;
        continue;
      }
      if (out is RelayFailed) {
        widget.onError(out);
        setState(() {
          _load = null;
          _failure = out;
        });
        return;
      }
      if (out case RelayOk(:final data)) _answers.add(data);
      // Sent: a retry after a later refusal must not send it twice.
      if (repo != null) {
        _pick(() => _picked.remove(repo));
        unawaited(keepLastRepo(repo));
      }
    }
    // Refused everywhere: nothing went out, so the text and picks stay.
    if (failed ?? (_answers.isEmpty ? refused.values.firstOrNull : null)
        case final failure?) {
      if (!mounted) return;
      widget.onError(failure);
      return setState(() {
        _load = null;
        _failure = failure;
      });
    }
    await _draft.finish();
    if (!mounted) return;
    await Navigator.of(context).maybePop(
      SentTasks(
        _answers,
        manual: title.startsWith(kManualTitle),
        skipped: [...refused.keys],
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
    final ok =
        newTaskValid(_body.text) && _targets().isNotEmpty && _load == null;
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
                    if (_open && _targets().isNotEmpty) {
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

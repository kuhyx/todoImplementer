/// The Notes page: every note of the todo store, the closed ones too, as a
/// grid that never scrolls down. It took the place of the Todo app (kuhy,
/// 2026-12-31): search, filter, read, reopen, close.
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/archive.dart';
import 'package:todo_implementer/model/sessions_view.dart' show ageOf;
import 'package:todo_implementer/shell/place.dart';
import 'package:todo_implementer/sync/archive_feed.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/page_address.dart';
import 'package:todo_implementer/ui/archive/archive_filters.dart';
import 'package:todo_implementer/ui/archive/archive_glyphs.dart';
import 'package:todo_implementer/ui/archive/archive_sheet.dart';
import 'package:todo_implementer/ui/archive/archive_spoken.dart';
import 'package:todo_implementer/ui/archive/archive_tile.dart';
import 'package:todo_implementer/ui/board/first_picture.dart';
import 'package:todo_implementer/ui/board/glyphs.dart';
import 'package:todo_implementer/ui/click_place.dart';
import 'package:todo_implementer/ui/load_progress.dart';
import 'package:todo_implementer/ui/pc_input.dart';
import 'package:todo_implementer/ui/shade.dart';

/// How long the typing rests before the search runs.
const kSearchRest = Duration(milliseconds: 200);

/// The page over [feed].
class ArchivePage extends StatefulWidget {
  /// Creates the page; [clock] is for tests.
  const new({
    required this.feed,
    this.jump,
    this.clock = DateTime.now,
    super.key,
  });

  /// The notes.
  final ArchiveFeed feed;

  /// A note to open (the address names it), cleared once it is open.
  final ValueNotifier<String?>? jump;

  /// The time the ages are measured against.
  final DateTime Function() clock;

  @override
  State<ArchivePage> createState() => _ArchivePageState();
}

class _ArchivePageState extends State<ArchivePage> {
  final _search = TextEditingController();
  late final AppLifecycleListener _life;
  bool _shown = false;
  LoadSteps _wait = LoadSteps();
  RelayFailed? _failed;
  ArchiveQuery _query = const ArchiveQuery();
  Timer? _rest;

  @override
  void initState() {
    super.initState();
    _life = AppLifecycleListener(onShow: () => _shown ? _sync() : null);
    widget.feed.notes.addListener(_moved);
    widget.jump?.addListener(_follow);
  }

  /// Each turn to the tab reads what changed; behind another tab nothing is.
  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final shown = Visibility.of(context);
    if (shown == _shown) return;
    _shown = shown;
    if (shown) _sync();
  }

  @override
  void dispose() {
    _life.dispose();
    _rest?.cancel();
    widget.feed.notes.removeListener(_moved);
    widget.jump?.removeListener(_follow);
    _search.dispose();
    super.dispose();
  }

  void _sync() => unawaited(_read());

  Future<void> _read() async {
    if (_wait.isFinished) _wait = LoadSteps();
    final failed = await _wait.run(widget.feed.sync);
    if (!mounted) return;
    setState(() => _failed = failed);
    _follow();
  }

  void _moved() {
    firstPicture.show();
    setState(() {});
    _follow();
  }

  /// Opens the note the address asked for, once it is here. After the frame:
  /// the page may be building for the first time.
  void _follow() {
    final id = widget.jump?.value;
    if (id == null || widget.feed.find(id) == null) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || widget.jump?.value != id) return;
      widget.jump?.value = null;
      _open(id);
    });
  }

  void _open(String id) {
    final note = widget.feed.find(id);
    if (note == null) return;
    showModalBottomSheet<void>(
      context: context,
      routeSettings: RouteSettings(name: archiveAddress(id)),
      isScrollControlled: true,
      useSafeArea: true,
      constraints: const BoxConstraints(),
      showDragHandle: true,
      builder: (sheet) => ClickPlace.open(
        note.title,
        child: ArchiveSheet(
          key: ValueKey('archive-sheet-$id'),
          note: note,
          feed: widget.feed,
          onOpen: (next) {
            Navigator.of(sheet).pop();
            _open(next);
          },
        ),
      ),
    ).ignore();
  }

  void _typed(String q) {
    _rest?.cancel();
    _rest = Timer(
      kSearchRest,
      () => setState(() => _query = _query.copyWith(q: q)),
    );
  }

  void _reset() {
    _rest?.cancel();
    _search.clear();
    setState(() => _query = const ArchiveQuery());
  }

  void _filters(List<ArchiveNote> all) => showModalBottomSheet<void>(
    context: context,
    showDragHandle: true,
    isScrollControlled: true,
    builder: (_) => ArchiveFilters(
      all: all,
      query: _query,
      onChanged: (q) => setState(() => _query = q),
    ),
  ).ignore();

  @override
  Widget build(BuildContext context) {
    final all = widget.feed.notes.value;
    if (all == null) return Center(child: _waiting());
    final now = widget.clock();
    final items = visibleNotes(all, _query);
    place.holds('archive', !_query.isEmpty);
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: AppSpacing.sm),
      child: Column(
        children: [
          _toolbar(all, items.length),
          const SizedBox(height: AppSpacing.xs),
          _statuses(all),
          const SizedBox(height: AppSpacing.xs),
          Expanded(
            child: items.isEmpty
                ? Center(
                    child: Icon(
                      Icons.inventory_2_outlined,
                      key: const Key('archive-empty'),
                      size: AppSpacing.xxl * 2,
                      color: context.shade(AppPalette.lineDark),
                    ),
                  )
                : MousePager(
                    child: FitGrid(
                      key: const Key('archive-grid'),
                      itemCount: items.length,
                      columns: MediaQuery.sizeOf(context).width < 600 ? 2 : 4,
                      minSquare: 0.55,
                      itemBuilder: (_, i) => ClickPlace.card(
                        items[i].title,
                        child: ArchiveTile(
                          key: ValueKey('note-${items[i].id}'),
                          note: items[i],
                          age: switch (items[i].updated) {
                            final at? => ageOf(at, now),
                            null => '',
                          },
                          onOpen: () => _open(items[i].id),
                        ),
                      ),
                    ),
                  ),
          ),
        ],
      ),
    );
  }

  /// Before the first notes: the loader, or why the PC could not be read.
  Widget _waiting() => switch (_failed) {
    final failed? when _wait.isFinished => Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        failureNote(failed, key: const Key('archive-failure')),
        archiveButton('retry', Icons.refresh, () => setState(_sync)),
      ],
    ),
    _ => LoadProgress(_wait, spoken: 'notes'),
  };

  Widget _toolbar(List<ArchiveNote> all, int shown) => Row(
    children: [
      Expanded(
        child: Semantics(
          label: spoken['search'],
          textField: true,
          child: TextField(
            key: const Key('archive-search'),
            controller: _search,
            decoration: const InputDecoration(prefixIcon: Icon(Icons.search)),
            onChanged: _typed,
          ),
        ),
      ),
      if (_failed case final failed?)
        failureGlyph(failed, key: const Key('archive-failure')),
      archiveButton(
        'filters',
        Icons.filter_list,
        () => _filters(all),
        on: _query.filtered,
      ),
      if (!_query.isEmpty) archiveButton('reset', Icons.close, _reset),
      Text(
        '$shown/${all.length}',
        key: const Key('archive-count'),
        style: TextStyle(
          color: context.shade(AppPalette.mutedOnDark),
          fontSize: AppTextSize.caption,
        ),
      ),
    ],
  );

  Widget _statuses(List<ArchiveNote> all) => Wrap(
    spacing: AppSpacing.xs,
    children: [
      for (final s in kNoteStatuses)
        _StatusChip(
          status: s,
          count: all.where((n) => n.status == s).length,
          on: _query.statuses.contains(s),
          onTap: () => setState(() {
            final now = _query.statuses;
            _query = _query.copyWith(
              statuses: now.contains(s) ? ({...now}..remove(s)) : {...now, s},
            );
          }),
        ),
    ],
  );
}

class _StatusChip extends StatelessWidget {
  const new({
    required this.status,
    required this.count,
    required this.on,
    required this.onTap,
  });

  final String status;
  final int count;
  final bool on;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Semantics(
    label: '$status ($count)',
    button: true,
    selected: on,
    excludeSemantics: true,
    child: FilterChip(
      key: ValueKey('archive-chip-$status'),
      selected: on,
      showCheckmark: false,
      onSelected: (_) => onTap(),
      label: Row(
        mainAxisSize: MainAxisSize.min,
        spacing: AppSpacing.xs,
        children: [
          Icon(
            noteIcon(status),
            size: AppTextSize.body,
            // On the gold fill the tone would not show.
            color: on
                ? Theme.of(context).colorScheme.onPrimary
                : context.shade(noteTone(status)),
          ),
          Text('$count'),
        ],
      ),
    ),
  );
}

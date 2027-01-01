/// The usage page: a glyph tab per view, a
/// filter sheet, a back glyph for detail routes, and the view's blocks in a
/// sideways pager. Every request goes over the relay (`tokens`, the `usage`
/// node).
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/usage/columns.dart';
import 'package:todo_implementer/model/usage/route.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/usage_relay.dart';
import 'package:todo_implementer/ui/load_progress.dart';
import 'package:todo_implementer/ui/usage/blocks.dart';
import 'package:todo_implementer/ui/usage/filter_sheet.dart';
import 'package:todo_implementer/ui/usage/freshness.dart';
import 'package:todo_implementer/ui/usage/glyphs.dart';
import 'package:todo_implementer/ui/usage/pager.dart';
import 'package:todo_implementer/ui/usage/phases.dart';
import 'package:todo_implementer/ui/usage/views/load.dart';
import 'package:todo_implementer/ui/shade.dart';

/// One-word tooltip for each tab icon.
String tabTooltip(UsageView v) => switch (v) {
  UsageView.overview => 'spend',
  UsageView.sessions => 'sessions',
  UsageView.items => 'items',
  UsageView.efficiency => 'efficiency',
  UsageView.autonomy => 'autonomy',
  UsageView.levers => 'levers',
  UsageView.context => 'context',
  UsageView.anomalies => 'anomalies',
  UsageView.ab => 'abtest',
  UsageView.more => 'more',
  UsageView.session => 'session',
  UsageView.file => 'file',
  UsageView.panel => 'panel',
};

/// Usage page fed by [relay].
class UsagePage extends StatefulWidget {
  /// Creates the page.
  const new({required this.relay, super.key});

  /// The link to the PC.
  final UsageRelay relay;

  @override
  State<UsagePage> createState() => _UsagePageState();
}

class _UsagePageState extends State<UsagePage> {
  final List<UsageRoute> _stack = [const UsageRoute(UsageView.overview)];
  UsageFilters _filters = const UsageFilters();
  final Map<String, TableState> _tables = {};

  /// What is on screen; null while there is nothing to show yet.
  List<UsageBlock>? _blocks;
  Object? _error;
  bool _busy = true;
  LoadSteps _wait = LoadSteps();

  /// The build time (epoch seconds) of what is shown, when the PC said it.
  double? _asOf;

  /// Whether what is shown is the kept copy.
  bool _kept = false;

  int _load = 0;
  Timer? _again;
  DateTime _loaded = DateTime.now();
  bool _visible = true;

  UsageRoute get _route => _stack.last;

  @override
  void initState() {
    super.initState();
    _reload();
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    // Back on the statistics tab: keep the content and read it again.
    final visible = Visibility.of(context);
    final due = DateTime.now().difference(_loaded) > kShownFresh;
    if (visible && !_visible && !_busy && due) _reload(keep: true);
    _visible = visible;
  }

  @override
  void dispose() {
    _again?.cancel();
    super.dispose();
  }

  /// Draws the kept copy (or a first page) at once, then the live answer.
  /// With [keep] the content stays and only the live answer is read.
  void _reload({bool keep = false, bool reask = true}) {
    _again?.cancel();
    setState(() {
      _busy = true;
      _wait = LoadSteps();
      _error = null;
      if (!keep) {
        _blocks = null;
        _asOf = null;
        _kept = false;
      }
    });
    final load = ++_load;
    unawaited(_wait.run(() => _fill(load, keep: keep, reask: reask)));
  }

  Future<void> _fill(
    int load, {
    required bool keep,
    required bool reask,
  }) async {
    final view = _route.view;
    final arg = _route.arg;
    final filters = _filters;
    bool late() => !mounted || load != _load;
    Future<(List<UsageBlock>, PhaseRelay)> pass(Phase phase) async {
      final relay = PhaseRelay(widget.relay, phase);
      return (await loaderFor(view)(ViewContext(relay, filters), arg), relay);
    }

    void show(List<UsageBlock> blocks, PhaseRelay relay) => setState(() {
      _blocks = blocks;
      _asOf = relay.asOf;
      _kept = relay.phase == Phase.kept;
    });

    if (!keep) {
      for (final phase in [
        Phase.kept,
        if (view == UsageView.sessions || view == UsageView.anomalies)
          Phase.firstPage,
      ]) {
        try {
          final (blocks, relay) = await pass(phase);
          if (late()) return;
          show(blocks, relay);
          break;
        } on Object {
          // Nothing kept, or no first page: the full read says why.
          if (late()) return;
        }
      }
    }
    try {
      final (blocks, relay) = await pass(Phase.live);
      if (late()) return;
      show(blocks, relay);
      // The PC answered with the last build and is making a new one.
      if (relay.stale && reask) {
        _again = Timer(kAskAgain, () => _reload(keep: true, reask: false));
      }
    } on Object catch (e) {
      if (late()) return;
      _error = e;
    }
    setState(() {
      _busy = false;
      _loaded = DateTime.now();
    });
  }

  void _go(UsageRoute r, {bool push = true}) {
    if (push) {
      _stack.add(r);
    } else {
      _stack
        ..clear()
        ..add(r);
    }
    _reload();
  }

  void _back() {
    _stack.removeLast();
    _reload();
  }

  String _tableKey(String id) => '${_route.view.name}/${_route.arg}/$id';

  Future<void> _openFilters() async {
    final kept = widget.relay.kept('', '');
    final index = kept != null
        ? RelayOk(kept)
        : await widget.relay.tokens('', '');
    if (!mounted) return;
    final next = await showModalBottomSheet<UsageFilters>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (_) => FilterSheet(
        filters: _filters,
        index: index is RelayOk ? index.data : const <String, dynamic>{},
      ),
    );
    if (next != null && next != _filters) {
      _filters = next;
      _reload();
    }
  }

  Widget _bar() => SizedBox(
    height: 48,
    child: Row(
      children: [
        if (_stack.length > 1)
          IconButton(
            key: const ValueKey('usage-back'),
            tooltip: 'back',
            icon: const Icon(Icons.arrow_back, semanticLabel: 'Back'),
            onPressed: _back,
          ),
        Expanded(
          child: SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Row(
              children: [
                for (final v in tabViews)
                  (_route.tab == v ? IconButton.filled : IconButton.new)(
                    key: ValueKey('usage-tab-${v.name}'),
                    isSelected: _route.tab == v,
                    tooltip: tabTooltip(v),
                    icon: Icon(
                      viewGlyphs[v]!.$1,
                      semanticLabel: viewGlyphs[v]!.$2,
                    ),
                    onPressed: () => _go(UsageRoute(v), push: false),
                  ),
              ],
            ),
          ),
        ),
        IconButton(
          key: const ValueKey('usage-filters'),
          tooltip: 'filters',
          icon: Badge(
            isLabelVisible: _filters.active,
            smallSize: 8,
            child: const Icon(
              Icons.filter_alt_outlined,
              semanticLabel: 'Filters',
            ),
          ),
          onPressed: () => unawaited(_openFilters()),
        ),
      ],
    ),
  );

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(horizontal: AppSpacing.sm),
    child: Column(
      children: [
        _bar(),
        Expanded(
          child: Freshness(
            load: _busy && _blocks != null ? _wait : null,
            kept: _kept,
            asOf: _asOf,
            error: _blocks == null ? null : _error,
            retry: () => _reload(keep: true),
            child: _content(),
          ),
        ),
      ],
    ),
  );

  Widget _content() {
    final blocks = _blocks;
    if (blocks == null) {
      if (_error case final e? when !_busy) {
        return UsageError(error: e, retry: _reload);
      }
      return Center(
        child: LoadProgress(_wait, spoken: viewGlyphs[_route.view]!.$2),
      );
    }
    return BlockPager(
      key: ValueKey('${_tableKey('')}?${_filters.panelQuery()}'),
      blocks: blocks,
      tableState: (id) => _tables[_tableKey(id)] ?? const TableState(),
      onTableState: (id, s) => setState(() => _tables[_tableKey(id)] = s),
      open: _go,
    );
  }
}

/// A failed load: the code as a glyph on a red tint, retry and copy.
class UsageError extends StatelessWidget {
  /// Creates the view.
  const new({required this.error, required this.retry, super.key});

  /// What failed ([UsageFailure] or any other error).
  final Object error;

  /// Loads again.
  final VoidCallback retry;

  @override
  Widget build(BuildContext context) {
    final code = error is UsageFailure
        ? (error as UsageFailure).failed.code
        : 'internal';
    final icon = switch (code) {
      'offline' => Icons.cloud_off,
      'disabled' => Icons.block,
      _ => Icons.error_outline,
    };
    return Center(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(
            icon,
            size: 48,
            color: context.tone(Tone.danger),
            semanticLabel: code,
          ),
          Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              IconButton(
                key: const ValueKey('usage-retry'),
                tooltip: 'retry',
                icon: const Icon(Icons.refresh, semanticLabel: 'Retry'),
                onPressed: retry,
              ),
              IconButton(
                key: const ValueKey('usage-copy-error'),
                tooltip: 'copy',
                icon: const Icon(Icons.copy, semanticLabel: 'Copy error'),
                onPressed: () =>
                    unawaited(Clipboard.setData(ClipboardData(text: '$error'))),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

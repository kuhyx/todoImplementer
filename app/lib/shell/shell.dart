import 'dart:math';

import 'package:design_system/design_system.dart';
import 'package:flutter/foundation.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/shell/place.dart';
import 'package:todo_implementer/sync/page_address.dart';
import 'package:todo_implementer/ui/shade.dart';

/// One page of the shell: its navigation icon and its placeholder glyph.
@immutable
class ShellPage {
  /// Creates a page entry.
  const new({required this.key, required this.icon, required this.semantics});

  /// Stable key of the page body, used by tests.
  final String key;

  /// Icon on the navigation bar and as the empty-page glyph.
  final IconData icon;

  /// Screen-reader label only; textgate keeps the visible UI text-free.
  final String semantics;
}

/// The board, sessions, usage and notes pages, in navigation order.
const shellPages = <ShellPage>[
  ShellPage(key: 'board', icon: Icons.view_kanban_outlined, semantics: 'Board'),
  ShellPage(key: 'sessions', icon: Icons.terminal, semantics: 'Sessions'),
  ShellPage(key: 'usage', icon: Icons.insights_outlined, semantics: 'Usage'),
  ShellPage(
    key: 'archive',
    icon: Icons.inventory_2_outlined,
    semantics: 'Notes',
  ),
];

/// Four-page shell: icon-only navigation bar over the page bodies, each kept
/// alive once opened; a hidden one runs no animation.
///
/// A page that is null (the relay is not ready) is its glyph.
class Shell extends StatefulWidget {
  /// Creates the shell; [board] is the board page body (null: its glyph).
  const new({
    this.board,
    this.sessions,
    this.usage,
    this.archive,
    this.jump,
    this.home,
    this.initial,
    this.onPage,
    this.first,
    this.address,
    super.key,
  });

  /// Key of the page to open first (the PC page's URL path, the phone's last
  /// tab); null or a name no page has is the board. A session in [jump] wins.
  final String? initial;

  /// Told each page he turns to.
  final ValueChanged<String>? onPage;

  /// A page to push over the shell on its first frame (the PC page's
  /// `/issues`, `/gateway` or `#umbrella=`).
  final Widget? first;

  /// The browser's address, which the tabs write and follow; null on the
  /// phone.
  final PageAddress? address;

  /// A session id to show (a board session card's tap): the shell turns to
  /// the Sessions page, which opens it.
  final ValueListenable<String?>? jump;

  /// Turns to the board when it fires (a tap on the notification).
  final Listenable? home;

  /// The board page, once the relay is ready.
  final Widget? board;

  /// The sessions page, once the relay is ready.
  final Widget? sessions;

  /// The usage page, once the relay is ready.
  final Widget? usage;

  /// The page of every note, once the relay is ready.
  final Widget? archive;

  @override
  State<Shell> createState() => _ShellState();
}

class _ShellState extends State<Shell> {
  late int _index = max(
    0,
    shellPages.indexWhere(
      (p) =>
          p.key == (widget.jump?.value == null ? widget.initial : 'sessions'),
    ),
  );

  /// Pages opened so far. A page is built the first time its tab is picked
  /// and kept from then on (460be3e7): building the board again on each
  /// return listened to the gate's one usage stream twice, and the throw
  /// showed as a grey screen; kept, it also keeps its filters and scroll.
  late final Set<int> _opened = {_index};

  @override
  void initState() {
    super.initState();
    place.tab = shellPages[_index].key;
    widget.jump?.addListener(_follow);
    widget.home?.addListener(_home);
    widget.address
      ?..home = _path(_index)
      ..wanted.addListener(_wish);
    if (widget.first case final page?) {
      final at = RouteSettings(name: widget.address?.bar.current);
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted) return;
        Navigator.of(context)
            .push(MaterialPageRoute<void>(settings: at, builder: (_) => page))
            .ignore();
      });
    }
  }

  @override
  void didUpdateWidget(Shell old) {
    super.didUpdateWidget(old);
    if (old.jump != widget.jump) {
      old.jump?.removeListener(_follow);
      widget.jump?.addListener(_follow);
    }
  }

  @override
  void dispose() {
    widget.address?.wanted.removeListener(_wish);
    widget.jump?.removeListener(_follow);
    widget.home?.removeListener(_home);
    super.dispose();
  }

  static String _path(int i) => i == 0 ? '/' : '/${shellPages[i].key}';

  void _go(int i) {
    setState(() {
      _index = i;
      _opened.add(i);
    });
    place.tab = shellPages[i].key;
    widget.address?.tab(_path(i));
    widget.onPage?.call(shellPages[i].key);
  }

  void _home() => _go(0);

  void _follow() {
    if (widget.jump?.value == null) return;
    _go(shellPages.indexWhere((p) => p.key == 'sessions'));
  }

  /// The browser went to another address: turns to its page. A page that is
  /// none of the shell's (`/issues`) opens over the board.
  void _wish() {
    final path = widget.address?.wanted.value?.split('#').first;
    _go(max(0, shellPages.indexWhere((p) => '/${p.key}' == path)));
  }

  Widget _body(ShellPage page) =>
      switch (page.key) {
        'board' => widget.board,
        'sessions' => widget.sessions,
        'usage' => widget.usage,
        'archive' => widget.archive,
        _ => null,
      } ??
      Center(
        child: Icon(
          page.icon,
          size: AppSpacing.xxl * 2,
          color: context.shade(AppPalette.mutedOnDark),
          semanticLabel: page.semantics,
        ),
      );

  @override
  Widget build(BuildContext context) => Scaffold(
    body: SafeArea(
      child: IndexedStack(
        index: _index,
        children: [
          for (final (i, p) in shellPages.indexed)
            if (_opened.contains(i))
              TickerMode(
                key: ValueKey(p.key),
                enabled: i == _index,
                child: _body(p),
              )
            else
              const SizedBox.shrink(),
        ],
      ),
    ),
    bottomNavigationBar: NavigationBar(
      selectedIndex: _index,
      labelBehavior: NavigationDestinationLabelBehavior.alwaysHide,
      onDestinationSelected: _go,
      destinations: [
        for (final p in shellPages)
          NavigationDestination(
            key: ValueKey('nav-${p.key}'),
            icon: Icon(p.icon),
            label: p.semantics,
          ),
      ],
    ),
  );
}

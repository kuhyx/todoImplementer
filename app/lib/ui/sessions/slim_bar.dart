/// The slim sheet's two toggles (kuhy, 2026-12-22: "bottom bar should be one
/// line even on mobile top bar should hide everything wxcept claude reponses
/// and thinking"): the bar ends in [MoreButton], which opens the panel with
/// the pickers and actions above it; the panel's [ShowAllButton] brings back
/// the title, prompts and tool rows.
library;

import 'package:material_ui/material_ui.dart';

/// Opens and closes the panel over the bar; a dot on it says a button in
/// there answers what waits ([alert], its words for the screen reader). Once
/// open the dot is on that button (kuhy, 2026-12-25: "it looks like call to
/// action but there is no actipn").
class MoreButton extends StatelessWidget {
  /// Creates the button; its key is `[prefix]-more`.
  const new({
    required this.prefix,
    required this.open,
    required this.onTap,
    this.spoken = '',
    super.key,
  });

  /// Key prefix (`sheet`, `session`).
  final String prefix;

  /// The panel is open.
  final bool open;

  /// Toggles it.
  final VoidCallback onTap;

  /// Why the dot shows; empty for none.
  final String spoken;

  @override
  Widget build(BuildContext context) => Semantics(
    label: spoken.isEmpty ? 'more actions' : 'more actions: $spoken',
    button: true,
    expanded: open,
    excludeSemantics: true,
    child: IconButton(
      key: Key('$prefix-more'),
      tooltip: 'more',
      onPressed: onTap,
      icon: Badge(
        isLabelVisible: spoken.isNotEmpty && !open,
        child: Icon(open ? Icons.expand_more : Icons.more_vert),
      ),
    ),
  );
}

/// Switches between Claude's words only and everything.
class ShowAllButton extends StatelessWidget {
  /// Creates the button; its key is `[prefix]-show-all`.
  const new({
    required this.prefix,
    required this.all,
    required this.onTap,
    this.marked = false,
    super.key,
  });

  /// Key prefix (`sheet`, `session`).
  final String prefix;

  /// Everything shows.
  final bool all;

  /// What waits is in what it shows: the dot is on it until then.
  final bool marked;

  /// Toggles it.
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Semantics(
    label: 'show the title, prompts and tool calls',
    button: true,
    toggled: all,
    excludeSemantics: true,
    child: (all ? IconButton.filled : IconButton.new)(
      key: Key('$prefix-show-all'),
      tooltip: 'all',
      isSelected: all,
      onPressed: onTap,
      icon: Badge(
        isLabelVisible: marked && !all,
        child: Icon(all ? Icons.visibility : Icons.visibility_off_outlined),
      ),
    ),
  );
}

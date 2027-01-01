/// How a card's sheet comes over the board.
library;

import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/sync/page_address.dart';
import 'package:todo_implementer/ui/board/card_sheet.dart';
import 'package:todo_implementer/ui/board/card_top.dart';
import 'package:todo_implementer/ui/click_place.dart';

/// Shows [sheet]; [still] is without the slide, a quarter of the second a
/// page may take to load (DOCS-page-load.md).
Future<void> showCard(
  BuildContext context,
  CardSheet sheet, {
  bool still = false,
}) => showModalBottomSheet<void>(
  context: context,
  sheetAnimationStyle: still ? AnimationStyle.noAnimation : null,
  routeSettings: RouteSettings(name: cardAddress(sheet.card.id)),
  isScrollControlled: true,
  // full screen, not Material 3's 640 dp wide sheet: all the room goes to
  // the session (kuhy, 2026-12-16)
  useSafeArea: true,
  constraints: const BoxConstraints(),
  showDragHandle: false, // the theme draws one, CardTop draws its own
  builder: (_) =>
      ClickPlace.open(sheet.card.name, child: CardTop(child: sheet)),
);

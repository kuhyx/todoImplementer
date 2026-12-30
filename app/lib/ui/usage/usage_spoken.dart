/// Names that only the screen reader says, never painted: the one-word rule
/// does not count them (repo-contract.toml).
library;

import 'package:todo_implementer/ui/usage/blocks.dart';

/// Screen-reader name of a level.
String levelName(Level level) => switch (level) {
  Level.green => 'on target',
  Level.grey => 'no data',
  Level.red => 'off target',
};

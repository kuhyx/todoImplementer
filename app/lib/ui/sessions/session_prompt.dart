/// The prompt of Claude Code's own one of kuhy's sessions waits at, with
/// Allow and Deny (kuhy, 2026-12-29: "yes"; DOCS-term-asking.md). The whole
/// command is there to read before Allow: a long one scrolls, never cut.
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/sessions.dart';

/// The command, why Claude asks, and the two buttons.
class SessionPrompt extends StatelessWidget {
  /// Creates the block.
  const new({
    required this.asking,
    required this.maxHeight,
    required this.onAnswer,
    super.key,
  });

  /// What it asks.
  final SessionAsking asking;

  /// How tall the command and the reason may get before they scroll.
  final double maxHeight;

  /// Sends Allow (true) or Deny; null while a request of the sheet runs.
  final ValueChanged<bool>? onAnswer;

  @override
  Widget build(BuildContext context) {
    final answer = onAnswer;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: AppSpacing.sm),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          ConstrainedBox(
            constraints: BoxConstraints(maxHeight: maxHeight),
            child: SingleChildScrollView(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  SelectableText(
                    asking.command,
                    key: const Key('session-ask-command'),
                    style: const TextStyle(fontFamily: 'monospace'),
                  ),
                  if (asking.reason.isNotEmpty) Text(asking.reason),
                ],
              ),
            ),
          ),
          const SizedBox(height: AppSpacing.sm),
          Wrap(
            spacing: AppSpacing.sm,
            runSpacing: AppSpacing.xs,
            children: [
              FilledButton(
                key: const Key('session-allow'),
                onPressed: answer == null ? null : () => answer(true),
                child: const Text('Allow'),
              ),
              OutlinedButton(
                key: const Key('session-deny'),
                onPressed: answer == null ? null : () => answer(false),
                child: const Text('Deny'),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

/// The device a session is on, when it is not the PC that runs the board
/// (DOCS-sessions-devices.md): a laptop, a phone or another PC.
library;

import 'package:design_system/design_system.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/ui/shade.dart';

/// Icon of a device, its name in the tooltip.
class DeviceGlyph extends StatelessWidget {
  /// Creates the glyph of [device] ("laptop kuchynet", "phone").
  const new(this.device, {super.key});

  /// The device as the server names it.
  final String device;

  @override
  Widget build(BuildContext context) => Tooltip(
    message: device,
    child: Icon(
      switch (device.split(' ').first) {
        'laptop' => Icons.laptop,
        'phone' => Icons.smartphone,
        _ => Icons.computer,
      },
      size: AppTextSize.body,
      color: context.shade(AppPalette.mutedOnDark),
    ),
  );
}

import 'dart:typed_data';

/// The phone has no page to paste into: never calls [take].
void Function() listenPageFiles(
  Future<void> Function(String name, Uint8List bytes) take,
) => () {};

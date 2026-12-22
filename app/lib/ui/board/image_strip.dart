/// The image row under a text box: gallery, camera and file buttons, the
/// reason glyph of a refused item, and one #N chip per image (its thumbnail)
/// or file (its name, kuhy 2026-12-22: "attach anything") with a remove
/// button (textgate: glyphs, the numbers kuhy asked for, and reasons only as
/// screen-reader text). Pastes come in through the box's
/// own `contentInsertionConfiguration` ([ImageAttach.paste]) on the phone and
/// through the page (paste or drop, any file) on the PC.
library;

import 'dart:async';

import 'package:design_system/design_system.dart';
import 'package:file_selector/file_selector.dart';
import 'package:flutter/services.dart';
import 'package:image_picker/image_picker.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/sync/page_files.dart';
import 'package:todo_implementer/ui/board/image_attach.dart';
import 'package:todo_implementer/ui/pc_input.dart';

/// Where a picked image comes from.
enum PickFrom {
  /// The system photo picker.
  gallery,

  /// The camera app.
  camera,
}

/// Picks up to [room] images from [from]; empty when kuhy cancels.
typedef PickImages = Future<List<Uint8List>> Function(PickFrom from, int room);

/// The room the strip asks for: no limit (T2426).
const int kPickAll = 0;

// Long side and JPEG quality the platform re-encodes to: a phone photo
// lands near 0.5 MB, well inside one image_upload request.
const double _side = 1600;
const int _quality = 80;

/// The platform picker (image_picker): downscaled and re-encoded on the
/// phone; read as bytes so the web build works too.
Future<List<Uint8List>> pickImages(PickFrom from, int room) async {
  final picker = ImagePicker();
  final files = from == PickFrom.camera || room == 1
      ? [
          ?await picker.pickImage(
            source: from == PickFrom.camera
                ? ImageSource.camera
                : ImageSource.gallery,
            maxWidth: _side,
            maxHeight: _side,
            imageQuality: _quality,
          ),
        ]
      : await picker.pickMultiImage(
          maxWidth: _side,
          maxHeight: _side,
          imageQuality: _quality,
          limit: room < 2 ? null : room, // 0: as many as kuhy picks
        );
  return [for (final f in files) await f.readAsBytes()];
}

/// The picker every strip uses; tests swap it.
PickImages imagePicker = pickImages;

/// Picks any files: (name, bytes) each; empty when kuhy cancels.
typedef PickFiles = Future<List<(String, Uint8List)>> Function();

/// The system document picker (file_selector), any type.
Future<List<(String, Uint8List)>> pickFiles() async => [
  for (final f in await openFiles()) (f.name, await f.readAsBytes()),
];

/// The file picker every strip uses; tests swap it.
PickFiles filePicker = pickFiles;

/// Hands over the files pasted into or dropped on the page until the
/// returned call.
typedef PageFiles = void Function() Function(
  Future<void> Function(String name, Uint8List bytes) take,
);

/// The page every strip listens to; tests swap it.
PageFiles pageFiles = listenPageFiles;

/// Glyph and screen-reader reason of a refusal.
(IconData, String) problemGlyph(ImageProblem p) => switch (p) {
  ImageProblem.type => (
    Icons.broken_image_outlined,
    'Not a PNG, JPEG, WebP or GIF image',
  ),
  ImageProblem.size => (
    Icons.photo_size_select_large,
    'Too large for this message, even shrunk',
  ),
  ImageProblem.unavailable => (
    Icons.no_photography_outlined,
    'The picker or camera gave no image',
  ),
};

/// The row for [attach]; keys start with [prefix]. With a [field] the
/// buttons fold into one + menu before it, [trailing] (the send arrow) ends
/// the row and the chips go in a strip above: one line even on a phone
/// (kuhy, 2026-12-22).
class ImageStrip extends StatefulWidget {
  /// Creates the row.
  const new({
    required this.attach,
    required this.prefix,
    this.field,
    this.trailing,
    this.onSend,
    super.key,
  });

  /// The text field to put between the buttons and [trailing].
  final Widget? field;

  /// What ends the row (the send arrow): after the field, or after the
  /// chips when there is no field (the add-task page, T2352).
  final Widget? trailing;

  /// What Ctrl+Enter in the [field] does; null while send is off.
  final FutureOr<void> Function()? onSend;

  /// The box's images.
  final ImageAttach attach;

  /// Key prefix (`detail`, `sheet`, `nt`).
  final String prefix;

  @override
  State<ImageStrip> createState() => _ImageStripState();
}

class _ImageStripState extends State<ImageStrip> {
  /// The strips on screen, newest last: a paste goes to the sheet on top.
  static final List<_ImageStripState> _open = [];

  bool _busy = false;
  final _menu = MenuController();
  late final void Function() _stop;

  @override
  void initState() {
    super.initState();
    _open.add(this);
    _stop = pageFiles((name, bytes) async {
      if (_open.last == this) await widget.attach.addFile(bytes, name);
    });
  }

  @override
  void dispose() {
    _open.remove(this);
    _stop();
    super.dispose();
  }

  Future<void> _pick(PickFrom from) async {
    _menu.close();
    final attach = widget.attach;
    setState(() => _busy = true);
    try {
      for (final bytes in await imagePicker(from, kPickAll)) {
        await attach.add(bytes);
      }
    } on PlatformException {
      attach.refuse(ImageProblem.unavailable);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _pickFiles() async {
    _menu.close();
    final attach = widget.attach;
    setState(() => _busy = true);
    try {
      for (final (name, bytes) in await filePicker()) {
        await attach.addFile(bytes, name);
      }
    } on PlatformException {
      attach.refuse(ImageProblem.unavailable);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget _button(PickFrom from, IconData icon, String spoken) => IconButton(
    key: Key('${widget.prefix}-${from.name}'),
    icon: Icon(icon, semanticLabel: spoken),
    onPressed: _busy ? null : () => _pick(from),
  );

  // A chip drawn by hand: InputChip asserts when its avatar is taller than
  // its label, and the thumbnail is the point of the chip.
  Widget _chip(int i, Uint8List bytes, String? name) => Container(
    key: ValueKey('${widget.prefix}-image-${i + 1}'),
    margin: const EdgeInsets.only(right: AppSpacing.xs),
    padding: const EdgeInsets.only(left: AppSpacing.xs),
    decoration: BoxDecoration(
      border: Border.all(color: Theme.of(context).colorScheme.outline),
      borderRadius: BorderRadius.circular(AppSpacing.sm),
    ),
    child: Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        if (name == null)
          ClipRRect(
            borderRadius: BorderRadius.circular(AppSpacing.xs),
            child: Image.memory(
              bytes,
              width: AppSpacing.xl,
              height: AppSpacing.xl,
              fit: BoxFit.cover,
              gaplessPlayback: true,
            ),
          )
        else ...[
          const Icon(Icons.insert_drive_file_outlined),
          ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 120),
            child: Text(name, overflow: TextOverflow.ellipsis),
          ),
        ],
        const SizedBox(width: AppSpacing.xs),
        Text('#${i + 1}'),
        IconButton(
          visualDensity: VisualDensity.compact,
          icon: Icon(
            Icons.close,
            semanticLabel:
                'Remove ${name == null ? 'image' : 'file'} #${i + 1}',
          ),
          onPressed: () => widget.attach.remove(i),
        ),
      ],
    ),
  );

  Widget _state() {
    final problem = widget.attach.problem;
    if (_busy || widget.attach.busy) {
      return SizedBox.square(
        key: Key('${widget.prefix}-image-busy'),
        dimension: AppSpacing.md,
        child: const CircularProgressIndicator(
          strokeWidth: 2,
          semanticsLabel: 'Adding images',
        ),
      );
    }
    if (problem == null) return const SizedBox.shrink();
    return Icon(
      problemGlyph(problem).$1,
      key: Key('${widget.prefix}-image-problem'),
      color: AppPalette.danger,
      semanticLabel: problemGlyph(problem).$2,
    );
  }

  Widget _chips(List<Uint8List> images) {
    final names = widget.attach.names;
    return SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      child: Row(
        children: [for (final (i, b) in images.indexed) _chip(i, b, names[i])],
      ),
    );
  }

  List<Widget> _sources() => [
    _button(PickFrom.gallery, Icons.photo_library_outlined, 'Gallery'),
    _button(PickFrom.camera, Icons.photo_camera_outlined, 'Camera'),
    IconButton(
      key: Key('${widget.prefix}-files'),
      icon: const Icon(Icons.attach_file, semanticLabel: 'Files'),
      onPressed: _busy ? null : _pickFiles,
    ),
  ];

  /// The + before a field: its menu holds the three sources.
  Widget _plus() => MenuAnchor(
    controller: _menu,
    menuChildren: [Row(mainAxisSize: MainAxisSize.min, children: _sources())],
    child: IconButton(
      key: Key('${widget.prefix}-attach'),
      icon: const Icon(Icons.add, semanticLabel: 'Attach'),
      onPressed: _busy
          ? null
          : () => _menu.isOpen ? _menu.close() : _menu.open(),
    ),
  );

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: widget.attach,
    builder: (context, _) {
      final images = widget.attach.images;
      final field = widget.field;
      if (field == null) {
        return Row(
          children: [
            ..._sources(),
            _state(),
            Expanded(child: _chips(images)),
            ?widget.trailing,
          ],
        );
      }
      return Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (images.isNotEmpty) _chips(images),
          Row(
            children: [
              _plus(),
              _state(),
              Expanded(
                child: CtrlEnter(onSend: widget.onSend, child: field),
              ),
              ?widget.trailing,
            ],
          ),
        ],
      );
    },
  );
}

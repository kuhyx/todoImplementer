// Any file beside the images (kuhy, 2026-12-22: "attach anything not only
// images ... files, pdfs, documents, binaries whatever"): a picked file is
// `[File #N]`, numbered with the images, drawn by its name, and goes up with
// its name (`image_upload`) or inline (`{data_b64, name}`).
import 'dart:convert';
import 'dart:typed_data';

import 'package:design_system/design_system.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:todo_implementer/model/json.dart';
import 'package:todo_implementer/sync/board_relay.dart';
import 'package:todo_implementer/sync/page_files.dart';
import 'package:todo_implementer/ui/board/board_page.dart';
import 'package:todo_implementer/ui/board/image_attach.dart';
import 'package:todo_implementer/ui/board/image_strip.dart';
import 'package:todo_implementer/ui/board/image_tags.dart';

import '../support/detail_harness.dart';
import '../support/fakes.dart';

final Uint8List png = base64Decode(tinyPng);
final Uint8List pdf = Uint8List.fromList('%PDF-1.7 report'.codeUnits);

ImageAttach _attach(TextEditingController text) =>
    ImageAttach(text, shrink: (bytes, room) async => bytes);

void main() {
  test(
    'a file and an image share one numbering; a file keeps its name',
    () async {
      final text = TextEditingController();
      final attach = _attach(text);
      await attach.addFile(png, 'shot.png');
      await attach.addFile(pdf, 'Report.pdf');
      expect(text.text, '[Image #1] [File #2] ');
      expect(attach.names, [null, 'Report.pdf']);
      expect(attach.inline(), [
        {'data_b64': base64Encode(png)},
        {'data_b64': base64Encode(pdf), 'name': 'Report.pdf'},
      ]);
      attach.remove(0);
      expect(text.text, '[File #1] ');
      expect(attach.names, ['Report.pdf']);
    },
  );

  test('a file over one relay request is refused by size', () async {
    final attach = _attach(TextEditingController());
    await attach.addFile(Uint8List(kMaxImageBytes + 1), 'big.bin');
    expect(attach.problem, ImageProblem.size);
    expect(attach.images, isEmpty);
  });

  test('a very long file name keeps its ending, inside the limit', () async {
    final attach = ImageAttach(TextEditingController());
    await attach.addFile(pdf, '${'a' * 240}.pdf');
    expect(attach.names.single, hasLength(kMaxFileName));
    expect(attach.names.single, endsWith('a.pdf'));
  });

  testWidgets('a paste on the page goes to the strip on top', (tester) async {
    final takes = <Future<void> Function(String, Uint8List)>[];
    pageFiles = (take) {
      takes.add(take);
      return () => takes.remove(take);
    };
    addTearDown(() => pageFiles = listenPageFiles);
    final under = _attach(TextEditingController());
    final top = _attach(TextEditingController());
    Widget page({required bool both}) => MaterialApp(
      home: Scaffold(
        body: Column(
          children: [
            ImageStrip(attach: under, prefix: 'a'),
            if (both) ImageStrip(attach: top, prefix: 'b'),
          ],
        ),
      ),
    );
    Future<void> paste() async {
      for (final take in takes.toList()) {
        await take('Report.pdf', pdf);
      }
      await tester.pump();
    }

    await tester.pumpWidget(page(both: true));
    await paste();
    expect(top.names, ['Report.pdf']);
    expect(under.names, isEmpty);
    await tester.pumpWidget(page(both: false));
    await paste();
    expect(top.names, hasLength(1));
    expect(under.names, ['Report.pdf']);
    await tester.pumpWidget(const SizedBox());
    expect(takes, isEmpty);
  });

  test('dropTag renumbers images and files alike', () {
    expect(
      dropTag('[Image #1] [File #2] [Image #3] [File #4]', 2),
      '[Image #1] [Image #2] [File #3]',
    );
  });

  testWidgets('the card sheet picks a PDF, shows its name, uploads it named', (
    tester,
  ) async {
    filePicker = () async => [('Report.pdf', pdf)];
    addTearDown(() => filePicker = pickFiles);
    pixel6a(tester);
    final relay = FakeRelay();
    await tester.pumpWidget(
      MaterialApp(
        theme: buildDarkTheme(),
        home: Scaffold(
          body: SafeArea(child: BoardPage(relay: relay)),
        ),
      ),
    );
    relay.push(
      boardJson([
        card('c1', actions: [action('send')]),
      ]),
    );
    await settle(tester);
    await tester.tap(find.byKey(const ValueKey('card-c1')));
    await settle(tester);
    await tester.tap(find.byKey(const Key('sheet-attach')));
    await settle(tester);
    await tester.tap(find.byKey(const Key('sheet-files')));
    await settle(tester);
    expect(find.text('Report.pdf'), findsOneWidget);
    final box = find.byKey(const Key('send-text'));
    expect(tester.widget<TextField>(box).controller!.text, '[File #1] ');
    final send = find.byKey(const ValueKey('action-send'));
    await tester.ensureVisible(send);
    await tester.pump();
    await tester.tap(send);
    await settle(tester);
    final (kind, body) = relay.acts.first;
    expect(kind, 'image_upload');
    expect(body['args'] ?? body, containsPair('name', 'Report.pdf'));
  });
}

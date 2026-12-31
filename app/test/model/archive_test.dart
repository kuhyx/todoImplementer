import 'package:flutter_test/flutter_test.dart';
import 'package:todo_implementer/model/archive.dart';

import '../support/archive_fakes.dart';

void main() {
  test('the title is the first line that says something', () {
    String title(String text) =>
        ArchiveNote(noteJson('aaaaaaaa', text: text)).title;
    expect(title('\n# Fix the door\nmore'), 'Fix the door');
    expect(title('$kPicture\nafter'), 'after');
    expect(title(''), 'aaaaaaaa');
  });

  test('a note closed into another names it', () {
    final row = noteJson('a', evidence: 'merged into 1fa1b2c3 (twin)');
    expect(ArchiveNote(row).into, '1fa1b2c3');
    expect(ArchiveNote(noteJson('a')).into, isNull);
  });

  test('a search finds words anywhere, without accents, else close titles', () {
    final all = [
      for (final row in [
        noteJson('a', text: 'Shop\nkup żarówkę w sklepie'),
        noteJson('b', text: 'Kartka app', repo: 'kuhyx/kartka'),
        noteJson(
          'c',
          text: 'Other',
          status: 'done',
          priority: 'high',
          by: 'claude',
        ),
      ])
        ArchiveNote(row),
    ];
    List<String> ids(ArchiveQuery q) => [
      for (final n in visibleNotes(all, q)) n.id,
    ];
    expect(ids(const ArchiveQuery()), ['a', 'b', 'c']);
    expect(ids(const ArchiveQuery(q: 'sklepie zarowke')), ['a']);
    expect(ids(const ArchiveQuery(q: 'Kratka')), ['b']);
    expect(ids(const ArchiveQuery(statuses: {'done'})), ['c']);
    expect(ids(const ArchiveQuery(priority: 'high')), ['c']);
    expect(ids(const ArchiveQuery(repo: 'kuhyx/kartka')), ['b']);
    expect(ids(const ArchiveQuery(mine: true)), ['a', 'b']);
  });

  test('a text falls into pieces that lose nothing', () {
    final long = 'x' * (kPiece * 2 + 10);
    final pieces = piecesOf('first\n$kPicture\n\n$long\nlast');
    expect(pieces.first.text, 'first');
    expect(pieces.first.images.single.file, '1.png');
    final rest = pieces.skip(1).map((p) => p.text).join();
    expect(rest.replaceAll('\n', ''), '${long}last');
    expect(pieces.every((p) => p.text.length <= kPiece * 2), isTrue);
    expect(piecesOf(''), isEmpty);
  });
}

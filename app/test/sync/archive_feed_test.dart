import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:todo_implementer/sync/archive_feed.dart';
import 'package:todo_implementer/sync/archive_store_io.dart';
import 'package:todo_implementer/sync/board_relay.dart';

import '../support/archive_fakes.dart';
import '../support/fakes.dart';

void main() {
  late FakeRelay relay;
  late MemoryArchiveStore store;
  late ArchiveFeed feed;

  setUp(() {
    relay = FakeRelay();
    store = MemoryArchiveStore();
    feed = ArchiveFeed(relay: relay, store: store);
  });

  List<String> ids() => [for (final n in feed.notes.value!) n.id];
  List<Object?> asked() => [
    for (final (kind, body) in relay.sent)
      if (kind == 'notes') body['since'],
  ];

  test('reads page after page, the last changed first', () async {
    relay.scripts['notes'] = [
      notesPage(
        [noteJson('a', updated: '2026-12-01T10:00:00')],
        left: 1,
        at: '2026-12-01T10:00:00.000000',
      ),
      notesPage([noteJson('b')]),
    ];
    expect(await feed.sync(), isNull);
    expect(asked(), ['', stampOf('2026-12-01T10:00:00.000000')]);
    expect(ids(), ['b', 'a']);
    expect(store.saves, 1);
    expect(store.kept!['stamp'], stampOf('2026-12-30T10:00:00.000000'));
  });

  test('starts from the kept copy, a day before its stamp', () async {
    store.kept = {
      'stamp': stampOf('2026-12-30T10:00:00.000000'),
      'notes': [noteJson('a'), noteJson('b')],
    };
    relay.outcomes['notes'] = notesPage([], gone: ['b']);
    await feed.sync();
    expect(asked(), ['2026-12-29T10:00:00.000Z']);
    expect(ids(), ['a']);
  });

  test('a sync that brings nothing new writes nothing', () async {
    relay.outcomes['notes'] = notesPage([noteJson('a')]);
    await feed.sync();
    await feed.sync();
    expect(store.saves, 1);
  });

  test(
    'without the PC the kept copy shows and the reason comes back',
    () async {
      store.kept = {
        'stamp': '',
        'notes': [noteJson('a')],
      };
      relay.outcomes['notes'] = const RelayFailed(
        code: 'offline',
        error: 'away',
      );
      expect((await feed.sync())!.code, 'offline');
      expect(ids(), ['a']);
    },
  );

  test('pages read before the link broke show with the next sync', () async {
    relay.scripts['notes'] = [
      notesPage([noteJson('a')], left: 1),
      const RelayFailed(code: 'offline', error: 'away'),
    ];
    expect(await feed.sync(), isNotNull);
    relay.outcomes['notes'] = notesPage([]);
    expect(await feed.sync(), isNull);
    expect(ids(), ['a']);
    expect(store.saves, 1);
  });

  test("a change takes the PC's answer, or his pick while it waits", () async {
    relay.outcomes['notes'] = notesPage([
      noteJson('a', status: 'done', evidence: 'merged'),
    ]);
    await feed.sync();
    relay.outcomes['note_set'] = RelayOk({
      'ok': true,
      'note': {
        'id': 'a',
        'status': 'todo',
        'priority': 'medium',
        'evidence': '',
      },
    });
    expect(await feed.change('a', status: 'todo'), isNull);
    expect(relay.sent.last.$2, {
      'args': {'id': 'a', 'status': 'todo'},
    });
    expect(feed.find('a')!.status, 'todo');
    expect(feed.find('a')!.evidence, '');
    relay.outcomes['note_set'] = const RelayOk({'queued': true});
    await feed.change('a', priority: 'high');
    expect(feed.find('a')!.priority, 'high');
    relay.outcomes['note_set'] = const RelayFailed(code: 'no', error: 'no');
    expect((await feed.change('a', priority: 'low'))!.code, 'no');
    expect(feed.find('a')!.priority, 'high');
  });

  test('the file keeps the notes; a damaged one reads as none', () async {
    final dir = await Directory.systemTemp.createTemp('archive');
    addTearDown(() => dir.delete(recursive: true));
    final file = FileArchiveStore(root: () async => dir);
    expect(await file.load(), isNull);
    final copy = {
      'stamp': 's',
      'notes': [noteJson('a')],
    };
    await file.save(copy);
    expect(await file.load(), copy);
    await File('${dir.path}/archive.z').writeAsString('broken');
    expect(await file.load(), isNull);
  });
}

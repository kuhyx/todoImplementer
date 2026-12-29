import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/send_tries.dart';
import 'package:todo_implementer/sync/step_client.dart';

void main() {
  late LoadTrack track;
  late List<Completer<void>> puts;
  late List<String> ends;

  Future<void> put() => (puts..add(Completer())).last.future;

  void send({Future<void>? seen}) => unawaited(
    sendTries(
      put,
      track,
      seen: seen,
    ).then((_) => ends.add('landed'), onError: (Object e) => ends.add('$e')),
  );

  setUp(() {
    track = LoadSteps().track(Steps.phoneRequest)..at(LoadStep.write);
    puts = [];
    ends = [];
  });

  testWidgets('a write that stands still goes out again, three times at most', (
    tester,
  ) async {
    send();
    await tester.pump(const Duration(seconds: 7));
    track.sending(SendPhase.upload, bytes: 1, of: 2); // it moves
    await tester.pump(const Duration(seconds: 7));
    expect(puts, hasLength(1));
    await tester.pump(const Duration(seconds: 1));
    expect(puts, hasLength(2));
    await tester.pump(const Duration(minutes: 1));
    expect(puts, hasLength(kSendTries));
    puts[1].complete();
    await tester.pump();
    expect(ends, ['landed']);
    expect((track.retry, track.cancel), (null, null));
    expect(track.isDropped, isTrue); // the hung ones end too
  });

  testWidgets('one failed try does not end the others, the last one does', (
    tester,
  ) async {
    send();
    track.retry!();
    puts[0].completeError('first');
    await tester.pump();
    expect(ends, isEmpty);
    puts[1].completeError('second');
    await tester.pump();
    expect(ends, ['second']);
  });

  testWidgets('Cancel ends the wait, and nothing more goes out', (
    tester,
  ) async {
    send();
    track.cancel!();
    await tester.pump(const Duration(minutes: 1));
    expect(ends, ["Instance of 'SendCancelled'"]);
    expect(puts, hasLength(1));
  });

  testWidgets('a request seen in the database has landed', (tester) async {
    final seen = Completer<void>();
    send(seen: seen.future);
    seen.complete();
    await tester.pump();
    expect(ends, ['landed']);
  });

  test('the sending says what it waits for, and stops when dropped', () async {
    final load = LoadSteps();
    final track = load.track(Steps.phoneRequest);
    final seen = <String>[];
    final reply = Completer<http.StreamedResponse>();
    final client = StepClient(
      MockClient.streaming((request, body) async {
        seen.add(load.words);
        await for (final _ in body) {
          seen.add(load.words);
        }
        seen.add(load.words);
        return await reply.future;
      }),
    );
    final url = Uri.parse('http://db/req');
    final body = 'x' * 20 * 1024;
    final out = track.run(() => client.put(url, body: body));
    await pumpEventQueue();
    expect(seen, [
      'Sending the request: connecting',
      'Sending the request: uploading',
      'Sending the request: uploading, 16 of 20 KB',
      'Sending the request: waiting for the first reply',
    ]);
    reply.complete(http.StreamedResponse(const Stream.empty(), 200));
    await out;
    track.drop();
    await expectLater(
      track.run(() => client.put(url)),
      throwsA(isA<http.RequestAbortedException>()),
    );
  });
}

import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:todo_implementer/sync/http_relay.dart';
import 'package:todo_implementer/sync/load_steps.dart';
import 'package:todo_implementer/sync/step_client.dart';

void main() {
  test('a request goes step by step, and the bar never goes back', () async {
    final load = LoadSteps();
    final seen = <String>[];
    await load.run(() async {
      final track = LoadSteps.current!.track(Steps.phoneRequest);
      for (final step in Steps.phoneRequest) {
        track.at(step);
        seen.add('${load.number} of ${load.total}: ${load.words}');
      }
      final before = load.value;
      track.at(LoadStep.seal);
      expect(load.value, before);
      track.done();
      expect(load.words, LoadStep.show.words);
    });
    expect(seen.first, '1 of 6: Encrypting the request');
    expect(seen.last, '5 of 6: The PC prepares the answer');
    expect(load.value, 1);
  });

  test('two planned requests are counted before the second starts', () {
    final load = LoadSteps(requests: 2);
    final first = load.track(Steps.pageRequest);
    expect(load.total, 7);
    first.done();
    load.more(0);
    expect(load.total, 4);
  });

  test('background work and a finished wait do not count', () async {
    final load = LoadSteps();
    await load.run(() async {
      expect(LoadSteps.aside(() => LoadSteps.current), isNull);
      load.finish();
      expect(LoadSteps.current, isNull);
    });
  });

  test('a followed stream ends the wait with its first event', () async {
    final load = LoadSteps();
    final out = StreamController<int>();
    final got = load.follow(out.stream).first;
    expect(load.isFinished, isFalse);
    out.add(7);
    expect(await got, 7);
    expect(load.isFinished, isTrue);
    unawaited(out.close());
  });

  test('the PC page counts the bytes of the answer', () async {
    final load = LoadSteps();
    final seen = <String>{};
    load.addListener(() => seen.add(load.words));
    final body = StreamController<List<int>>();
    final relay = HttpRelay(
      client: StepClient(
        MockClient.streaming(
          (_, _) async => http.StreamedResponse(
            body.stream,
            200,
            contentLength: 4096,
            headers: {'content-type': 'application/json'},
          ),
        ),
      ),
      base: Uri.parse('http://pc/'),
      csrf: 't',
    );
    final out = load.run(() => relay.send('task_detail', {'card': 'a'}));
    await pumpEventQueue();
    expect(load.words, LoadStep.download.words);
    body.add(List.filled(2048, 32));
    await pumpEventQueue();
    expect(load.words, 'Downloading, 2 of 4 KB');
    body.add([...List.filled(2046, 32), 123, 125]);
    unawaited(body.close());
    await out;
    expect(load.isFinished, isTrue);
    expect(seen, contains(LoadStep.ask.words));
  });
}

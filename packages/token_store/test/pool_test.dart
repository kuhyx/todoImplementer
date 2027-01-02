import 'package:test/test.dart';
import 'package:token_store/src/pool.dart';

int _twice(int number) => number * 2;

void main() {
  final items = List.generate(40, (index) => index);
  final wanted = items.map(_twice).toList();

  test('the answers keep their order, here and on isolates', () async {
    expect(await mapAside(items, _twice, pool: 64).toList(), wanted);
    expect(await mapAside(items, _twice, pool: 1).toList(), wanted);
  });

  test('after its time it starts nothing more, but one part is done', () async {
    final past = DateTime.now().subtract(const Duration(seconds: 1));
    for (final (pool, done) in const [(64, 1), (1, 8)]) {
      await expectLater(
        mapAside(items, _twice, pool: pool, until: past).toList(),
        throwsA(
          isA<OutOfTime>()
              .having((stop) => stop.done, 'done', done)
              .having((stop) => stop.all, 'all', 40),
        ),
      );
    }
  });
}

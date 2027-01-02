import 'dart:io';

import 'package:test/test.dart';
import 'package:token_store/src/ingest.dart';
import 'package:token_store/src/places.dart';
import 'package:token_store/src/prices.dart';

/// A copy of a home folder with real transcripts. Without it there is
/// nothing to read and the test is skipped.
final String? _home = Platform.environment['TOKEN_STORE_HOME'];

void main() {
  test(
    'passes read a copy of a real home to its end, and the next does nothing',
    () async {
      final store =
          Platform.environment['TOKEN_STORE_DB'] ??
          '${Directory.systemTemp.createTempSync('token_store').path}/t.sqlite';
      final places = Places(_home!, store: store);
      final book = PriceBook.load('../../server/todoimpl/tokens/prices.json');
      const budget = Duration(seconds: 45);
      var pass = await ingest(places, book, budget);
      var rounds = 1;
      while (!pass.isComplete && rounds++ < 8) {
        pass = await ingest(places, book, budget);
      }
      expect(pass.isComplete, isTrue);
      final again = await ingest(places, book, budget);
      expect(again.parsed, 0);
      expect(again.isComplete, isTrue);
    },
    skip: _home == null ? 'TOKEN_STORE_HOME names no folder' : false,
    timeout: const Timeout(Duration(minutes: 8)),
  );
}

import 'package:test/test.dart';
import 'package:token_store/src/audit/notes_link.dart';

// What a word was before the words were read by hand.
final RegExp _word = RegExp(r'[\p{L}\p{N}]{3,}', unicode: true);
final RegExp _number = RegExp(r'^\p{Nd}+$', unicode: true);

void main() {
  for (final text in [
    'Fix tutor: perf.heavybuild held a slot (dart test -r failures-only)',
    'Zażółć gęślą JAŹŃ, İstanbul ab a1b ²³¹ x² 123 ٣٤٥ 12a',
    'emoji😀inside 𝔘𝔫𝔦 𝔘𝔫 日本語 のテスト é́té naïve_name end',
    '',
    'abc',
  ]) {
    test('the words of "$text"', () {
      expect(contentWords('$text the'), {
        for (final match in _word.allMatches(text.toLowerCase()))
          if (!_number.hasMatch(match[0]!)) match[0],
      });
    });
  }
}

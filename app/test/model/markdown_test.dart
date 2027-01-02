import 'package:flutter_test/flutter_test.dart';
import 'package:todo_implementer/model/markdown.dart';

/// Each run with the marks of its look: `B`old, `I`talic, `C`ode, its url.
String _show(MdBlock b) => [
  '${b.kind.name}${b.depth == 0 ? '' : b.depth}${b.marker}',
  for (final r in b.runs)
    '${r.bold ? 'B' : ''}${r.italic ? 'I' : ''}${r.code ? 'C' : ''}'
        '[${r.text}]${r.url ?? ''}',
].join(' ');

List<String> _read(String text) => parseMarkdown(text).map(_show).toList();

void main() {
  test('bold, italics and inline code, also in each other', () {
    expect(_read('**Freeze:** is *not* in `7d630750`.'), [
      'text B[Freeze:] [ is ] I[not] [ in ] C[7d630750] [.]',
    ]);
    expect(_read('**see `a**b` now** ***both***'), [
      'text B[see ] BC[a**b] B[ now] [ ] BI[both]',
    ]);
    expect(_read('``a ` b`` and `` `x` ``'), ['text C[a ` b] [ and ] C[`x`]']);
    expect(_read(r'\*\*not bold\*\*'), ['text [**not bold**]']);
  });

  test('what only looks like a mark stays as written', () {
    for (final text in [
      'lib/**/x and test/**/y',
      '*.dart and *.kt',
      '2 * 3 * 4 ** 5 ** 6',
      '__init__.py and some_snake_case_name',
      'an **open one',
      'a lone ` tick',
      '#123 is fixed',
      '-5 degrees',
      '| a | b |\n|---|---|\n| 1 | 2 |',
      'a[0](x y)',
    ]) {
      expect(_read(text), ['text [$text]']);
    }
  });

  test('links: named, bare, in bold; a file keeps its path', () {
    expect(_read('See [the **PR**](https://x.io/a_(b)) or https://y.io/c.'), [
      'text [See ] [the PR]https://x.io/a_(b) [ or ] '
          '[https://y.io/c]https://y.io/c [.]',
    ]);
    expect(_read('**https://x.io** (<https://y.io>)'), [
      'text B[https://x.io]https://x.io [ (] [https://y.io]https://y.io [)]',
    ]);
    expect(_read('[a.dart](app/lib/a.dart) [x](javascript:alert)'), [
      'text [a.dart] [ (app/lib/a.dart) ] [x] [ (javascript:alert)]',
    ]);
  });

  test('lists, with what lies in their items', () {
    expect(
      _read('''
Two things:
- **one**
  goes on
  - deeper
- two

  ```sh
  make test
    -k
  ```
  after it
1. first
2) second

Done.'''),
      [
        'text [Two things:]',
        'item• B[one] [\ngoes on]',
        'item1• [deeper]',
        'item• [two]',
        'code1 C[make test\n  -k]',
        'text1 [after it]',
        'item1. [first]',
        'item2) [second]',
        'text [Done.]',
      ],
    );
  });

  test('headings, paragraphs and code blocks', () {
    expect(_read('# What `x` does #\nline one\nline two\n\n\nnext'), [
      'heading B[What ] BC[x] B[ does]',
      'text [line one\nline two]',
      'text [next]',
    ]);
    expect(_read('~~~\n**raw**\n```\n~~~\n'), ['code C[**raw**\n```]']);
    expect(_read('so far:\n```dart\nfinal a = 1;'), [
      'text [so far:]',
      'code C[final a = 1;]',
    ]);
    expect(_read(''), isEmpty);
  });
}

import 'package:board/src/notes/compact.dart';
import 'package:board/src/notes/items.dart';
import 'package:board/src/notes/umbrella.dart';
import 'package:test/test.dart';

const String _note = '''
Umbrella: per-repo
- [ ] kuhyx/alpha (aaaa1111)
- [-] kuhyx/beta (bbbb2222)
- [ ] kuhyx/alpha (aaaa1111)
## kuhyx/alpha (aaaa1111)
Fix alpha
long text
Error-Signature: alpha:one
## kuhyx/beta (bbbb2222)
Fix beta
## kuhyx/alpha (aaaa1111)
Fix it again''';

void main() {
  test('each task has its label, its run and its box', () {
    final kids = children(_note, 'abcd1234');
    expect(kids.map((kid) => kid.label), [
      'aaaa1111-0',
      'bbbb2222-0',
      'aaaa1111-1',
    ]);
    expect(kids.last.cid, 'abcd1234-3');
    expect(kids.map((kid) => kid.dropped), [false, true, false]);
  });

  test('a tick closes one box and a closed task keeps its signature', () {
    final body = tick(_note, 'aaaa1111-0');
    expect(boxes(body).map((box) => box.mark), ['x', '-', ' ']);
    final short = compact(body);
    expect(short, isNot(contains('long text')));
    expect(short, contains('Error-Signature: alpha:one'));
    expect(children(short), hasLength(3));
  });

  test('a heading in a code fence is no section, a prompt has none', () {
    expect(sections('## a\n```\n## b\n```\n## c'), hasLength(2));
    expect(sections('## what\na\n## done:\nb'), isEmpty);
  });

  test('a closed section says why', () {
    expect(markDone('## a\nx\n## b', 1, ' it  works '), '''
## a
x
## [x] b
closed: it works''');
  });
}

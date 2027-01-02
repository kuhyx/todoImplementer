import 'package:test/test.dart';
import 'package:token_store/src/audit/model.dart';
import 'package:token_store/src/audit/records.dart';

Turn _turn(String id, {int context = 100, int output = 0, int calls = 0}) => (
  usage: {'output_tokens': output},
  context: context,
  model: 'm',
  isSidechain: false,
  messageId: id,
  toolCalls: calls,
  timestamp: 0,
);

void main() {
  test('the records of one message are one turn, a late one is dropped', () {
    final merger = TurnMerger();
    expect(merger.push(_turn('a', output: 1, calls: 1)), null);
    expect(merger.push(_turn('a', output: 9, calls: 1)), null);
    final done = merger.push(_turn('b'))!;
    expect((done.messageId, done.toolCalls), ('a', 2));
    expect(done.usage, {'output_tokens': 9});
    expect(merger.push(_turn('a'))!.messageId, 'b');
    expect(merger.isHolding, isFalse);
    expect(merger.flush(), null);
  });

  test('an image costs each later turn until a compaction', () {
    const image = AuditCall('Read', 1000, path: '/a/B.PNG');
    const text = AuditCall('Read', 1000, path: '/a/b.txt');
    final events = [
      ...[_turn('a'), image, text, _turn('b', context: 200)],
      ...[_turn('c', context: 200), _turn('d')],
    ];
    expect(imageCostOf(events), 200);
  });

  test('a window keeps what has no date', () {
    const window = (100.0, 200.0);
    const inside = {'timestamp': '1970-01-01T00:02:00Z'};
    const late = {'timestamp': '1970-01-01T00:04:00Z'};
    expect(isInWindow(inside, window), isTrue);
    expect(isInWindow(late, window), isFalse);
    expect(isInWindow(const {}, window), isTrue);
    final bounds = Bounds()..see(inside);
    expect(bounds.isInside(window), isTrue);
    expect((bounds..see(late)).isInside(window), isFalse);
  });

  test('a tool of a server names it', () {
    expect(const AuditCall('mcp__mail__read', 0).mcpServer, 'mail');
    expect(const AuditCall('Read', 0).mcpServer, null);
  });
}

import 'dart:convert';
import 'dart:io';

import 'package:sqlite3/sqlite3.dart';
import 'package:test/test.dart';
import 'package:token_store/src/ingest.dart';
import 'package:token_store/src/places.dart';
import 'package:token_store/src/prices.dart';

/// 2026-10-09: a fixed day.
const int _base = 1791600000;

/// The list price of 1000 tokens that Opus 5.5 wrote.
const double _reply = 0.02;

typedef Json = Map<String, Object?>;

String _iso(int at) => DateTime.fromMillisecondsSinceEpoch(
  (_base + at) * 1000,
  isUtc: true,
).toIso8601String();

Json _prompt(String text, int at) => {
  'type': 'user',
  'timestamp': _iso(at),
  'cwd': '/repo',
  'message': {'role': 'user', 'content': text},
};

Json _answer(String id, int at, {Object? block}) => {
  'type': 'assistant',
  'timestamp': _iso(at),
  'message': {
    'id': id,
    'model': 'claude-opus-5-5',
    'usage': {'output_tokens': 1000, 'cache_read_input_tokens': 0},
    'content': [
      block ?? const {'type': 'text', 'text': 'ok'},
    ],
  },
};

void main() {
  late Directory folder;
  late Places places;
  final book = PriceBook.load('../../server/todoimpl/tokens/prices.json');

  void write(String name, List<Json> lines) =>
      File('${folder.path}/.claude/projects/proj/$name')
        ..createSync(recursive: true)
        ..writeAsStringSync(
          lines.map((line) => '${jsonEncode(line)}\n').join(),
        );

  List<List<Object?>> ask(String sql) {
    final db = sqlite3.open(places.store);
    try {
      return db.select(sql).rows;
    } finally {
      db.close();
    }
  }

  Future<Pass> pass([Duration budget = const Duration(seconds: 30)]) =>
      ingest(places, book, budget);

  setUp(() {
    folder = Directory.systemTemp.createTempSync('token_store');
    places = Places(folder.path, store: '${folder.path}/t.sqlite');
    write('s1.jsonl', [
      _prompt('first', 0),
      _answer(
        'm1',
        10,
        block: {
          'type': 'tool_use',
          'id': 'ta',
          'name': 'Agent',
          'input': {'description': 'Find x', 'subagent_type': 'Explore'},
        },
      ),
      {
        'type': 'user',
        'timestamp': _iso(11),
        'message': {
          'role': 'user',
          'content': [
            {'type': 'tool_result', 'tool_use_id': 'ta', 'content': 'launched'},
          ],
        },
        'toolUseResult': {'agentId': 'abc'},
      },
      _answer('m2', 20),
      _prompt('second', 1000),
      _answer('m3', 1010, block: {'type': 'text', 'text': 'DONE: x'}),
    ]);
    write('s1/subagents/agent-abc.jsonl', [
      _prompt('task', 12),
      _answer('a1', 200),
    ]);
    File('${places.root}/proj/s1/subagents/agent-abc.meta.json')
        .writeAsStringSync('{"agentType": "Explore", "description": "Find x"}');
    // An agent that outlived /clear: nothing in s1 started it.
    write('s1/subagents/agent-zzz.jsonl', [
      _prompt('orphan', 30),
      _answer('z1', 40),
    ]);
  });
  tearDown(() => folder.deleteSync(recursive: true));

  test(
    'the cost of a session is that of its prompts and of the rest',
    () async {
      expect((await pass()).isComplete, isTrue);
      final [[usd, active, wall, tag]] = ask(
        'SELECT usd, active_s, wall_s, final_tag FROM session_summary'
        " WHERE key = 's1'",
      );
      expect(usd, closeTo(_reply * 5, 1e-9));
      // 0 to 200 with the agents, then 1000 to 1010.
      expect(active, closeTo(210, 1e-9));
      expect(wall, 1010);
      expect(tag, 'DONE');
      final prompts = ask(
        'SELECT usd_own + usd_sub FROM prompt_summary'
        " WHERE key = 's1' ORDER BY idx",
      );
      // The first one has its two answers and the agent that it started.
      expect(prompts.first.single, closeTo(_reply * 3, 1e-9));
      expect(ask('SELECT sub_key, prompt_idx FROM subagent_link ORDER BY 1'), [
        ['s1/agent-abc', 0],
        ['s1/agent-zzz', null],
      ]);
    },
  );

  test('a file that did not change is not read, and rows outlive it', () async {
    await pass();
    expect((await pass()).parsed, 0);
    File('${places.root}/proj/s1.jsonl').deleteSync();
    await pass();
    expect(ask('SELECT COUNT(*) FROM turns').single.single, 5);
  });

  test('a file that changed is read again and no row comes twice', () async {
    await pass();
    File('${places.root}/proj/s1.jsonl').writeAsStringSync(
      '${jsonEncode(_answer('m4', 1020))}\n',
      mode: FileMode.append,
    );
    expect((await pass()).parsed, 1);
    expect(ask('SELECT COUNT(*) FROM turns').single.single, 6);
  });

  test('a pass without time reads one file, and the next goes on', () async {
    final first = await pass(Duration.zero);
    expect((first.parsed, first.isComplete), (1, false));
    final rest = await pass();
    expect((rest.parsed, rest.isComplete), (2, true));
  });

  test('other isolates read a long list', () async {
    for (var i = 0; i < kPoolFiles; i++) {
      write('more$i.jsonl', [_prompt('p$i', i), _answer('n$i', i + 5)]);
    }
    final first = await pass(Duration.zero);
    expect((first.parsed, first.isComplete), (1, false));
    final rest = await pass();
    expect((rest.parsed, rest.isComplete), (kPoolFiles + 2, true));
    expect(ask('SELECT COUNT(*) FROM turns').single.single, kPoolFiles + 5);
  });
}

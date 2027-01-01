/// The six steps of a card in the browser demo, where the visitor's own agent
/// is the runner: the server's stage prompts (`prompts/texts.py`), reply
/// parsers (`runner/parsing.py`) and stage moves (DOCS-spec.md, "Stage
/// machine"), ported.
library;

import 'package:todo_implementer/model/json.dart';

/// The six work stages, in order.
const kSteps = ['spec', 'plan', 'implement', 'live_check', 'checks', 'ship'];

/// Stages at which nothing waits for a reply.
const kResting = ['backlog', 'failed', 'cancelled', 'done_manually', 'shipped'];

/// Fix attempts after a red live check, and after red checks.
const kLiveFixes = 1, kCheckFixes = 2;

/// One card: its note and its run.
class SiteNote {
  /// Creates a card.
  SiteNote({
    required this.id,
    required this.title,
    required this.updated,
    this.body = '',
    this.repo,
    this.repos = const [],
    this.priority = 'medium',
    this.stage = 'backlog',
  });

  /// Reads a kept card.
  factory SiteNote.fromJson(Json j) =>
      SiteNote(
          id: str(j, 'id'),
          title: str(j, 'title'),
          body: str(j, 'body'),
          repo: strOr(j, 'repo'),
          repos: strs(j, 'repos'),
          priority: str(j, 'priority', 'medium'),
          stage: str(j, 'stage', 'backlog'),
          updated: intOr(j, 'updated') ?? 0,
        )
        ..questions = [...objs(j, 'questions')]
        ..plan = str(j, 'plan')
        ..selfCheck = [...objs(j, 'self_check')]
        ..live = [...objs(j, 'live')]
        ..checksOutput = str(j, 'checks')
        ..failure = str(j, 'failure')
        ..liveFixes = intOr(j, 'live_fixes') ?? 0
        ..checkFixes = intOr(j, 'check_fixes') ?? 0;

  /// Card id.
  final String id;

  /// The note's title.
  String title;

  /// The note's text.
  String body;

  /// The repo, null for a note with none.
  String? repo;

  /// The repos of one task over several, else none.
  List<String> repos;

  /// `high`, `medium` or `low`.
  String priority;

  /// A step of [kSteps] or of [kResting].
  String stage;

  /// Epoch seconds of the last change.
  int updated;

  /// Spec questions: id, title, body, recommendation, answer.
  List<Json> questions = [];

  /// The pasted plan.
  String plan = '';

  /// `Cn: done` rows.
  List<Json> selfCheck = [];

  /// Live checklist rows.
  List<Json> live = [];

  /// The pasted output of the checks.
  String checksOutput = '';

  /// Output tail of the last failed step; non-empty makes implement a fix.
  String failure = '';

  /// Fix attempts used.
  int liveFixes = 0, checkFixes = 0;

  /// The kept form.
  Json toJson() => {
    'id': id,
    'title': title,
    'body': body,
    'repo': repo,
    'repos': repos,
    'priority': priority,
    'stage': stage,
    'updated': updated,
    'questions': questions,
    'plan': plan,
    'self_check': selfCheck,
    'live': live,
    'checks': checksOutput,
    'failure': failure,
    'live_fixes': liveFixes,
    'check_fixes': checkFixes,
  };

  /// Drops the run, keeping the note.
  void restart() {
    questions = [];
    plan = checksOutput = failure = '';
    selfCheck = [];
    live = [];
    liveFixes = checkFixes = 0;
    stage = doneCheck == null ? 'spec' : 'plan';
  }

  /// The note's done line (`board/precheck.py` DONE_LINE), if it has one.
  String? get doneCheck => _doneLine.firstMatch(body)?.group(1)?.trim();
}

final _doneLine = RegExp(
  r'^[ \t>*-]*(?:done(?: when| means)?|success|verify|acceptance|goal)'
  r'[ \t*]*:[ \t*]*(\S.*)$',
  caseSensitive: false,
  multiLine: true,
);

// --- Prompts (prompts/texts.py) ---

const _card = '❓ **Q1** - **<title>**: <body>\n➡️ <your recommended answer>';

const _selfCheck =
    'Self-check: walk every acceptance criterion, run the done_check yourself, '
    'and state per criterion `Cn: done` or `Cn: not done` plus one line of '
    'evidence.';

String _item(SiteNote n) => [
  'Item: ${n.title} (repo: ${n.repos.isEmpty ? n.repo ?? 'this one' : n.repos.join(', ')})',
  if (n.body.isNotEmpty) n.body,
  'done_check: ${n.doneCheck ?? 'none'}',
  if (n.questions.any((q) => str(q, 'answer').isNotEmpty)) ...[
    'Spec answers:',
    for (final q in n.questions)
      '- ${str(q, 'id')} ${str(q, 'title')}: ${str(q, 'answer')}',
  ],
].join('\n');

/// The prompt of the card's step, null where no agent is asked (the checks
/// are commands, ship is a click).
String? promptFor(SiteNote n) => switch (n.stage) {
  'spec' => [
    'Spec stage. Grill me on this item before any plan or code.',
    _item(n),
    'Reply with question cards only, exactly this format, a blank line between '
        'cards:',
    _card,
    'Ask the whole frontier at once; no question may depend on another in the '
        'same round.',
    'Facts on disk are yours to find; only decisions are mine. No prose, plan, '
        'code or edits.',
    'End with `Q:`. If nothing is open, reply only `D:`.',
  ].join('\n'),
  'plan' => [
    'override',
    'Plan stage. Research is fine; edit nothing in the repo.',
    _item(n),
    'Reply with the plan: `## Approach` (files to touch, short), '
        '`## Acceptance criteria`.',
    'Number criteria `C1.`, `C2.` ... Each is observable behaviour in the live '
        'app: `I do X, I see Y`.',
    'Never a test or code property. Cover the done_check if there is one.',
    'End with `D:`.',
  ].join('\n'),
  'implement' when n.failure.isNotEmpty => [
    'override',
    'Fix stage. The last live_check or checks run failed. Output tail:',
    '```\n${n.failure}\n```',
    _item(n),
    'Plan:\n${n.plan}',
    'Find the root cause, fix it, rerun only the failing test.',
    _selfCheck,
    'End with `D:`.',
  ].join('\n'),
  'implement' => [
    'override',
    'Implement stage.',
    _item(n),
    'Plan:\n${n.plan}',
    _selfCheck,
    'End with `D:`.',
  ].join('\n'),
  'live_check' => [
    'override',
    'Live check stage. Do not change code; only verify.',
    _item(n),
    'Plan:\n${n.plan}',
    'Start the changed thing; exercise every criterion for real, as a user '
        'would.',
    'Tests or reading code never count. No video.',
    'Reply with one line per criterion:',
    '- [x] C1: what I did -> what I saw   (use `- [ ]` if it failed or could '
        'not be tried, and say why)',
    'End with `D:`.',
  ].join('\n'),
  _ => null,
};

// --- Parsers (runner/parsing.py) ---

final _question = RegExp(
  r'^\s*❓️?\s*\*\*(Q\d+)\*\*\s*(?:[-:–—]\s*)?(?:\*\*(.+?)\*\*\s*:?\s*)?(.*?)\s*$',
  unicode: true,
);
final _questionJoined = RegExp(
  r'^\s*❓️?\s*\*\*(Q\d+)\s*[-:–—]\s*(.+?)\*\*\s*:?\s*(.*?)\s*$',
  unicode: true,
);
final _recommendation = RegExp(r'^\s*➡️?\s*(.*?)\s*$', unicode: true);
final _criteriaHeading = RegExp(
  r'^#+\s*acceptance criteria\b',
  caseSensitive: false,
);
const _id = r'C\d+(?:\s*\[[\w-]+\])?';
final _bullet = RegExp(
  '^\\s*(?:[-*]|\\d+[.)]|$_id[.:)]|\\*\\*$_id[.:)]?\\*\\*[.:)]?|'
  '$_id(?=\\s+\\(kuhy\\)))\\s+(.*\\S)',
);
final _selfRow = RegExp(
  r'^\s*(?:[-*]\s*)?`?(C\d+|.{2,}?)`?:\s*`?(done|not done)\b`?[\s:,.;()-]*(.*?)\)?`?\s*$',
  caseSensitive: false,
);
final _liveRow = RegExp(
  r'^\s*(?:[-*]\s*)?\[([ xX~])\]\s*(?:\*{0,2}(C\d+)\*{0,2}(?:\s*\[([\w-]+)\])?'
  r'\*{0,2}\s*[:.)–—-]?\s*\*{0,2}\s*)?(.*?)\s*$',
);

/// `❓ **Qn** - **title**: body` cards, each closed by a `➡️` line.
List<Json> parseQuestions(String text) {
  final cards = <String, Json>{};
  Json? current;
  for (final line in text.split('\n')) {
    final found =
        _question.firstMatch(line) ?? _questionJoined.firstMatch(line);
    if (found != null) {
      current = cards[found[1]!] = {
        'id': found[1],
        'title': found[2] ?? '',
        'body': found[3] ?? '',
        'recommendation': '',
        'answer': '',
      };
    } else if (current != null) {
      if (_recommendation.firstMatch(line) case final rec?) {
        current['recommendation'] = rec[1];
        current = null;
      } else if (line.trim().isNotEmpty) {
        current['body'] = '${current['body']}\n${line.trim()}'.trim();
      }
    }
  }
  return [...cards.values];
}

/// Bullets under `## Acceptance criteria`, up to the next heading.
List<String> parseCriteria(String plan) {
  final found = <String>[];
  var inside = false;
  for (final line in plan.split('\n')) {
    if (line.trimLeft().startsWith('#')) {
      inside = _criteriaHeading.hasMatch(line.trim());
    } else if (inside) {
      if (_bullet.firstMatch(line) case final m?) found.add(m[1]!);
    }
  }
  return found;
}

/// `Cn: done` / `Cn: not done` lines with their evidence.
List<Json> parseSelfCheck(String text) => [
  for (final line in text.split('\n'))
    if (_selfRow.firstMatch(line) case final m?)
      {
        'criterion': m[1]!.replaceAll('`', '').trim(),
        'done': m[2]!.toLowerCase() == 'done',
        'note': m[3],
      },
];

/// `- [x] C1: what I did -> what I saw` rows; `[ ]` failed, `[~]` deferred.
List<Json> parseLive(String text) => [
  for (final line in text.split('\n'))
    if (_liveRow.firstMatch(line) case final m?)
      {'criterion': m[2] ?? '', 'state': m[1]!.toLowerCase(), 'note': m[4]},
];

// --- Stage moves (DOCS-spec.md, "Stage machine") ---

final _endTag = RegExp(r'\n\s*[DQA]:\s*$');

/// Takes the agent's [reply] to the card's step. Null when it moved the card;
/// else why the reply was not taken.
String? applyReply(SiteNote n, String reply) {
  final text = reply.replaceAll('\r', '').trim();
  switch (n.stage) {
    case 'spec':
      final asked = parseQuestions(text);
      if (asked.isNotEmpty) {
        n
          ..questions = asked
          ..stage = 'spec_wait';
      } else if (text.endsWith('D:')) {
        n.stage = 'plan';
      } else {
        return 'no question cards (❓ **Q1** ... ➡️ ...) and no D: in the reply';
      }
    case 'plan':
      final plan = text.replaceFirst(_endTag, '').trim();
      if (parseCriteria(plan).isEmpty) {
        return 'no bullets under "## Acceptance criteria" in the reply';
      }
      n
        ..plan = plan
        ..stage = 'implement';
    case 'implement':
      final rows = parseSelfCheck(text);
      if (rows.isEmpty) return 'no "C1: done" lines in the reply';
      n
        ..selfCheck = rows
        ..failure = ''
        ..stage = 'live_check';
    case 'live_check':
      final rows = parseLive(text);
      if (rows.isEmpty) return 'no "- [x] C1: ..." rows in the reply';
      n.live = rows;
      final red = [
        for (final r in rows)
          if (str(r, 'state') == ' ')
            '${str(r, 'criterion')}: ${str(r, 'note')}',
      ];
      if (red.isEmpty) {
        n.stage = 'checks';
      } else {
        _fix(n, red.join('\n'), n.liveFixes++ < kLiveFixes);
      }
    default:
      return 'this step takes no reply';
  }
  return null;
}

/// Saves the answers (by question id) and moves to plan; refused while a
/// question has none.
String? applyAnswers(SiteNote n, Map<String, String> answers) {
  for (final q in n.questions) {
    q['answer'] = (answers[str(q, 'id')] ?? '').trim();
  }
  if (n.questions.any((q) => str(q, 'answer').isEmpty)) {
    return 'every question needs an answer';
  }
  n.stage = 'plan';
  return null;
}

/// The checks ran: green goes to ship, red back for a fix.
void applyChecks(SiteNote n, {required bool passed, required String output}) {
  n.checksOutput = output.trim();
  if (passed) {
    n.stage = 'ship';
    return;
  }
  final tail = n.checksOutput.length > 3000
      ? n.checksOutput.substring(n.checksOutput.length - 3000)
      : n.checksOutput;
  _fix(n, tail.isEmpty ? 'checks failed' : tail, n.checkFixes++ < kCheckFixes);
}

void _fix(SiteNote n, String tail, bool another) {
  n
    ..failure = tail
    ..stage = another ? 'implement' : 'failed';
}

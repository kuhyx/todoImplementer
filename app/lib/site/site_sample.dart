/// The demo's first board: invented notes and runs, dated back from now.
library;

import 'package:todo_implementer/site/site_flow.dart';

const _plan = '''
## Approach
`src/list.js`: keep the ticked items in storage and draw them last.

## Acceptance criteria
C1. I tick "flour", I see it move under the unticked items.
C2. I reload the page, I see "flour" still ticked.''';

/// The sample cards.
List<SiteNote> sampleNotes(DateTime now) {
  SiteNote note(
    String id,
    int hoursAgo,
    String title,
    String body, {
    String? repo,
    String stage = 'backlog',
    String priority = 'medium',
  }) => SiteNote(
    id: id,
    title: title,
    body: body,
    repo: repo,
    stage: stage,
    priority: priority,
    updated:
        now.subtract(Duration(hours: hoursAgo)).millisecondsSinceEpoch ~/ 1000,
  );

  return [
    note(
      's1',
      1,
      'Try me: add a dark theme to the timer page',
      'Open this card and press play. Each step gives you a prompt: copy it '
          'into your own coding agent, paste its reply back and apply. Nothing '
          'leaves your browser.',
      repo: 'bike-log',
      priority: 'high',
    ),
    note(
      's2',
      5,
      'Export rides as CSV',
      'A button on the ride list that saves every ride.\n'
          'Done: the file opens in a spreadsheet with one row per ride.',
      repo: 'bike-log',
    ),
    note(
      's3',
      30,
      'Ask grandma for the poppy seed cake recipe',
      'Not a code change.',
      priority: 'low',
    ),
    note(
        's4',
        2,
        'Scale a recipe to any number of servings',
        'The amounts should follow the servings.',
        repo: 'recipe-box',
        stage: 'spec_wait',
      )
      ..questions = [
        {
          'id': 'Q1',
          'title': 'Rounding',
          'body': 'How should 1.33 eggs show?',
          'recommendation': 'Round eggs up, weights to 5 g.',
          'answer': '',
        },
        {
          'id': 'Q2',
          'title': 'Range',
          'body': 'What servings can be picked?',
          'recommendation': '1 to 24.',
          'answer': '',
        },
      ],
    note(
      's5',
      3,
      'Keep ticked shopping items at the bottom',
      'Done: a ticked item moves down and stays ticked after a reload.',
      repo: 'recipe-box',
      stage: 'implement',
    )..plan = _plan,
    note(
        's6',
        8,
        'Show the total distance of the month',
        'Done: the ride list shows the sum of this month.',
        repo: 'bike-log',
        stage: 'checks',
      )
      ..plan =
          '## Acceptance criteria\n'
          'C1. I open the ride list, I see the distance of this month.'
      ..selfCheck = [
        {'criterion': 'C1', 'done': true, 'note': 'shows 84 km'},
      ]
      ..live = [
        {
          'criterion': 'C1',
          'state': 'x',
          'note': 'opened the list -> 84 km on top',
        },
      ],
    note(
        's7',
        50,
        'Search recipes by ingredient',
        'Done: typing "egg" lists the recipes with eggs.',
        repo: 'recipe-box',
        stage: 'shipped',
      )
      ..plan =
          '## Acceptance criteria\nC1. I type "egg", I see only the omelette.',
  ];
}

/// Names that only the screen reader says, never painted: the one-word rule
/// does not count them (repo-contract.toml). A painted one belongs elsewhere.
library;

import 'package:todo_implementer/model/sessions.dart';

/// Screen-reader name of a status tag.
String statusName(SessionStatus s) => switch (s) {
  SessionStatus.needsAction => 'needs action',
  SessionStatus.question => 'question',
  SessionStatus.untagged => 'no status tag',
  SessionStatus.running => 'running',
  SessionStatus.done => 'done',
  SessionStatus.continuing => 'continuing in a new session',
  SessionStatus.abandoned => 'abandoned: closed before its work ended',
};

/// Screen-reader name of a mark (null: the "all marks" filter).
String markName(SessionMark? m) => switch (m) {
  SessionMark.manual => 'marked done by hand',
  SessionMark.tag => 'done by its status tag',
  SessionMark.open => 'not done',
  null => 'any mark',
};

/// Screen-reader names of the page's controls (web `label`), never drawn.
const spoken = <String, String>{
  'resume': 'resume in a terminal',
  'resume-max': 'at most 5 terminals at once',
  'copy': 'copy the resume command',
  'handoff': 'move to the board',
  'handoff-max': 'at most 5 sessions at once',
  'copy-all': 'copy the resume commands',
  'mark': 'mark done',
  'unmark': 'remove the done mark',
  'marks': 'done mark',
  'delete': 'hold to move to the trash',
  'clear': 'clear the selection',
  'select-all': 'select all',
  'search': 'search',
  'filters': 'filters',
  'sort': 'sort',
  'show-done': 'show done sessions',
  'reset': 'reset the filters',
  'project': 'project',
  'idle': 'idle for more than this many days',
  'wait': 'waiting for the PC',
  'errors': 'copy the errors',
  'new': 'new session',
  'send': 'send to the session',
  'stop': 'stop the turn',
  'model': 'model of the last reply',
  'continued': 'went on in',
  'continues': 'continues an earlier session',
  'turn-running': 'a turn from the phone or the page runs',
  'waiting': 'waiting for you',
  'failed': 'the last turn failed',
  'unsent': 'unsent: goes out on the next sync',
  'sent': 'sent: Claude takes it in at its next step',
  'older': 'loading older entries',
  'working': 'Claude is working',
  'cut': 'cut at 4,000 characters',
};

/** Accessible names only: the page shows icons and numbers, these words live in `title` and `aria-label` (textgate). */
import type { IconName } from "@/components/icons";
import type { Mark, Status } from "@/sessions/schemas";

export const STATUS_LABEL: Record<Status, string> = {
  abandoned: "abandoned: closed before its work ended",
  continuing: "continuing in a new session",
  done: "done",
  needs_action: "needs action",
  question: "question",
  running: "running",
  untagged: "no status tag",
};

export const STATUS_ICON: Record<Status, IconName> = {
  abandoned: "abandoned",
  continuing: "continuing",
  done: "done",
  needs_action: "attention",
  question: "question",
  running: "running",
  untagged: "untagged",
};

/** The semantic token each status draws in: what wants kuhy is danger, unknown is warning, live work is info, finished is muted. */
export const STATUS_TONE: Record<Status, string> = {
  abandoned: "muted",
  continuing: "muted",
  done: "muted",
  needs_action: "danger",
  question: "danger",
  running: "info",
  untagged: "warning",
};

export const MARK_LABEL: Record<Mark, string> = { manual: "marked done by hand", open: "not done", tag: "done by its status tag" };
export const MARK_ICON: Record<Mark, IconName> = { manual: "person", open: "circle", tag: "tag" };

export const COLUMN_LABEL = {
  age: "idle time",
  group: "status",
  markRank: "done mark",
  project: "project",
  title: "title",
} as const;

export const COLUMN_ICON: Record<keyof typeof COLUMN_LABEL, IconName> = {
  age: "queued",
  group: "circle",
  markRank: "check",
  project: "folder",
  title: "all",
};

export const label = {
  armed: "click again to move to the trash",
  clearSelection: "clear the selection",
  copy: "copy the resume command",
  copyAll: "copy the resume commands",
  copyFailed: "the clipboard is not available",
  delete: "move to the trash",
  details: "details",
  filter: "filter",
  handoff: "move to the board",
  handoffMax: "at most 5 sessions at once",
  idleDays: "idle for more than this many days",
  loading: "reading the session transcripts",
  mark: "mark done",
  noToken: "the page has no CSRF token; reload it from the server",
  project: "project",
  reload: "load again",
  reset: "reset the filters",
  resume: "resume in a terminal",
  resumeMax: "at most 5 terminals at once",
  search: "search",
  select: "select",
  selectAll: "select all",
  showDone: "show done sessions",
  state: "left running outside the session: jobs and units, CI of its pushes, errors it could not fix",
  table: "sessions",
  unmark: "remove the done mark",
} as const;

/** The talk-to-a-session parts (transcript, compose, new session): names and the waits the loaders name. */
export const talk = {
  agent: "sub-agent call: its prompt and final result",
  close: "close",
  continuedBy: (title: string): string => `went on in ${title}: open it`,
  continues: "continues an earlier session",
  create: "start the session",
  cut: "cut at 4,000 characters",
  emptyText: "type a prompt first",
  failed: "the last turn failed",
  input: "input",
  model: "the session's last model: a send runs on it",
  name: "the session's own name",
  firstPromptBox: "first prompt of the new session",
  newSession: "new session",
  noToken: "the page has no CSRF token; reload it from the server",
  older: "load older entries",
  oneRepo: "pick one repo: a session runs in one checkout",
  output: "output",
  pickModel: "model",
  pickRepo: "pick a repo",
  pickTyped: "pick the typed repo or clear it",
  prompt: "your prompt",
  promptBox: "prompt for this session",
  readingRepos: "Reading the board's repos (GET /api/board)…",
  readingTranscript: "Reading the transcript…",
  reply: "Claude's reply",
  running: "a turn from the phone or the page runs",
  send: "send to this session",
  sending: "sending…",
  stop: "stop the turn",
  stopping: "stopping…",
  toolError: "the tool answered an error",
  tooManyImages: "at most 20 images and files",
  transcript: "transcript",
  waiting: "waiting for you: the turn ended and its transcript is unread",
  waitPoll: "Watching for Claude's next lines…",
  sentWaiting: "Sent: Claude takes it in at its next step",
} as const;

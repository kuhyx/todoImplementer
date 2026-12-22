/** Zod mirror of contracts/sessions.schema.json (and sessions-talk.schema.json): the shape is checked once, at the fetch boundary. */
import { z } from "zod";

export const STATUSES = ["needs_action", "question", "untagged", "running", "done", "continuing", "abandoned"] as const;
export const MARKS = ["manual", "tag", "open"] as const;

export const status = z.enum(STATUSES);
export const sessionId = z.string().regex(/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/v);

/** Another listed session: `continues` and `continued_by` of a row. */
export const sessionRef = z.strictObject({ id: sessionId, title: z.string() });

/** The last turn the phone or the page sent into a session (null for every other session). */
export const turn = z.strictObject({
  ended: z.number().nullable(),
  origin: z.enum(["phone", "web"]),
  reason: z.string().nullable(),
  started: z.number(),
  state: z.enum(["running", "ended", "failed", "stopped"]),
});

export const session = z.strictObject({
  continued_by: sessionRef.nullable(),
  continues: sessionRef.nullable(),
  cwd: z.string(),
  done: z.boolean(),
  group: z.union([z.literal(0), z.literal(1), z.literal(2), z.literal(3), z.literal(4)]),
  id: sessionId,
  last_assistant: z.string(),
  last_ts: z.string().nullable(),
  last_user: z.string(),
  manual_mark: z.literal("done").nullable(),
  mark: z.enum(MARKS),
  model: z.string().nullable(),
  movable: z.boolean(),
  move_reason: z.string().nullable(),
  name: z.string(),
  project: z.string(),
  resume_command: z.string(),
  send_ok: z.boolean(),
  send_reason: z.string().nullable(),
  status,
  stop_ok: z.boolean(),
  title: z.string(),
  turn: turn.nullable(),
  waiting: z.boolean(),
});

export const sessionList = z.strictObject({
  scan_ms: z.number().min(0),
  scanned: z.number().int().min(0),
  sessions: z.array(session),
});

/** The answer to every mutation, a refusal included (HTTP 200); `refused` is the guard working, not a crash. */
export const mutationResult = z.strictObject({
  argv: z.array(z.string()),
  ok: z.boolean(),
  refused: z.boolean(),
  /** send, new, stop: the session the turn runs in (new: the fresh id); null for the other mutations. */
  session: sessionId.nullable(),
  stderr: z.string(),
  stdout: z.string(),
  summary: z.string(),
});

/** One transcript row: a prompt or reply in full, or a tool call (a sub-agent's prompt and final result), or a late tool result. */
export const transcriptEntry = z.strictObject({
  agent: z.boolean(),
  cut: z.boolean(),
  error: z.boolean(),
  id: z.string().nullable(),
  input: z.string().nullable(),
  kind: z.enum(["prompt", "reply", "thinking", "tool", "result"]),
  name: z.string().nullable(),
  output: z.string().nullable(),
  text: z.string(),
  ts: z.string().nullable(),
});

/** GET /api/sessions/<id>/transcript: one page, with byte offsets to page back (`before=start`) or poll on (`after=end`). */
export const transcript = z.strictObject({
  end: z.number().int().min(0),
  entries: z.array(transcriptEntry),
  id: sessionId,
  more: z.boolean(),
  running: z.boolean(),
  start: z.number().int().min(0),
});

/** One new-session model button: an id POST /api/sessions/new takes (contracts new_body.model) and its short label. */
export interface ModelChoice { id: string; label: string; note?: "default" | undefined }
/**
 * The new-session picker's models until a board names its own (any card's `model` picker: the server's
 * modelfeed, the newest of each family). An older id here still runs its family's newest on the server.
 */
export const MODELS: readonly ModelChoice[] = [
  { id: "claude-fable-5-2", label: "Fable 5.2" },
  { id: "claude-opus-5-6", label: "Opus 5.6" },
  { id: "claude-sonnet-5-6", label: "Sonnet 5.6", note: "default" },
  { id: "claude-haiku-5-5", label: "Haiku 5.5" },
];
/** What the board's roles run unpinned (server modelpick.default_model): the new-session picker starts on it. */
export const DEFAULT_MODEL = "claude-sonnet-5-6";

export type Session = z.infer<typeof session>;
export type SessionList = z.infer<typeof sessionList>;
export type MutationResult = z.infer<typeof mutationResult>;
export type Status = z.infer<typeof status>;
export type Mark = (typeof MARKS)[number];
export type SessionRef = z.infer<typeof sessionRef>;
export type Transcript = z.infer<typeof transcript>;
export type TranscriptEntry = z.infer<typeof transcriptEntry>;
export type Turn = z.infer<typeof turn>;

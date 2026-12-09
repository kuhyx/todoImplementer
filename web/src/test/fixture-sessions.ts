/** Real-shaped /api/sessions payloads: the server's order (urgency group, newest first), a hand mark, a null time, a long reply. */
import type { MutationResult, Session, SessionList, Transcript, TranscriptEntry } from "@/sessions/schemas";

export const sid = (n: number): string => `${String(n).repeat(8)}-2222-4333-8444-555555555555`;

export function make(n: number, patch: Partial<Session> = {}): Session {
  const cwd = `/home/kuhy/src/app${String(n)}`;
  return {
    continued_by: null,
    continues: null,
    cwd,
    done: false,
    group: 0,
    id: sid(n),
    last_assistant: `A: approve push ${String(n)}\n\n- \`git push\``,
    last_ts: `2026-11-1${String(n)}T08:00:00.000Z`,
    last_user: `prompt ${String(n)}`,
    manual_mark: null,
    mark: "open",
    model: "claude-opus-5-5",
    movable: false,
    move_reason: "waits for your action (A:): answer it in its terminal",
    name: `Session ${String(n)}`,
    project: `app${String(n)}`,
    resume_command: `cd '${cwd}' && claude --resume ${sid(n)}`,
    send_ok: true,
    send_reason: null,
    status: "needs_action",
    stop_ok: false,
    title: `Session ${String(n)}`,
    turn: null,
    waiting: false,
    ...patch,
  };
}

/** Eight sessions, one per case the page must tell apart, in the server's order. */
export function sessionRows(): Session[] {
  return [
    make(1),
    make(2, { group: 0, last_ts: "2026-11-09T08:00:00.000Z", project: "alpha" }),
    make(3, { group: 1, status: "question", title: "" }),
    make(4, { group: 2, last_ts: null, movable: true, move_reason: null, status: "untagged" }),
    make(5, { group: 3, movable: true, move_reason: null, status: "running" }),
    make(6, { done: true, group: 4, manual_mark: "done", mark: "manual", status: "question" }),
    make(7, { done: true, group: 4, mark: "tag", status: "done" }),
    make(8, { done: true, group: 4, mark: "tag", status: "continuing" }),
  ];
}

export function sessionList(sessions: Session[] = sessionRows()): SessionList {
  return { scan_ms: 4.2, scanned: sessions.length + 3, sessions };
}

export function result(patch: Partial<MutationResult> = {}): MutationResult {
  return { argv: [], ok: true, refused: false, session: null, stderr: "", stdout: "", summary: "Done.", ...patch };
}

/** One transcript entry: a prompt by default. */
export function entry(patch: Partial<TranscriptEntry> = {}): TranscriptEntry {
  return { agent: false, cut: false, error: false, id: null, input: null, kind: "prompt", name: null, output: null, text: "hello", ts: "2026-11-20T08:00:00.000Z", ...patch };
}

export const tool = (id: string, patch: Partial<TranscriptEntry> = {}): TranscriptEntry =>
  entry({ id, input: `{"command": "ls ${id}"}`, kind: "tool", name: "Bash", output: `out ${id}`, text: `ls ${id}`, ...patch });

/** One transcript page of session `n`. */
export function transcriptPage(n: number, patch: Partial<Transcript> = {}): Transcript {
  return {
    end: 900,
    entries: [entry({ text: "reply with the word pong" }), tool("t1"), entry({ kind: "reply", text: "pong" })],
    id: sid(n),
    more: false,
    running: false,
    start: 400,
    ...patch,
  };
}

/** Zod mirrors of the GET/POST/SSE contracts (board, task, usage, version, live, response). */
import { z } from "zod";

import { askItem } from "@/lib/schemas-asks";
import { autonomy } from "@/lib/schemas-autonomy";
import {
  actions, apiError, checks, column, credits, epoch, lesson, limit, liveCheck, needs, question, selfCheck, stage, status,
  taskCard, usd,
} from "@/lib/schemas-common";
import { free } from "@/lib/schemas-free";
import { nolimit } from "@/lib/schemas-nolimit";
import { peerMessage, peerThread } from "@/lib/schemas-peer";
import { umbrellaDetail } from "@/lib/schemas-umbrella";

/** A usage row's run dir: a card's id, or `sess-<id8>` for a session's phone and page turns. */
const runId = z.string().regex(/^(?:[A-Za-z0-9]{8}-\d+|sess-[A-Za-z0-9]{8})$/);
const keyState = z.enum(["ok", "expiring", "expired", "invalid", "missing", "check_failed"]);

/** One of kuhy's own Claude Code sessions, a card in the same columns (DOCS-term.md, His own sessions). */
export const sessionCard = z.strictObject({
  attach_command: z.string().min(1).nullable(),
  column: z.enum(["running", "needs_you", "done"]),
  current: z.string(),
  cwd: z.string(),
  id: z.uuid(),
  kind: z.enum(["working", "needs", "finished", "done"]),
  model: z.string().nullable(),
  open_reason: z.string().min(1).nullable(),
  project: z.string(),
  resume_command: z.string().min(1),
  send_reason: z.string().min(1).nullable(),
  terminal: z.string().min(1).nullable(),
  title: z.string(),
  updated: z.number(),
});
export type SessionCard = z.infer<typeof sessionCard>;

export const board = z.strictObject({
  alert: z.strictObject({ kind: z.enum(["overage", "relay"]), text: z.string().min(1), until: epoch }).optional(),
  api_key: z
    .strictObject({
      expires: z.iso.date().nullable(),
      level: z.enum(["ok", "warn", "error"]),
      state: keyState,
      text: z.string().min(1),
    })
    .optional(),
  build: z.string().min(1),
  columns: z
    .array(z.strictObject({ count: z.number().int().min(0), id: column, label: z.string().min(1) }))
    .length(4),
  error: apiError.nullable().optional(),
  generated_at: epoch,
  limit,
  repos: z.array(z.string().min(1)),
  sessions: z.array(sessionCard).optional(),
  slots: z.strictObject({ used: z.number().int().min(0) }),
  tasks: z.array(taskCard),
});

export const taskDetail = z.strictObject({
  ask_items: z.array(askItem),
  asks: z.array(question),
  body: z.string(),
  branch: z.string().nullable(),
  card: taskCard,
  checks: checks.nullable(),
  diff: z
    .strictObject({
      files: z.array(
        z.strictObject({ added: z.number().int().min(0), path: z.string(), removed: z.number().int().min(0) }),
      ),
      patch: z.string(),
      truncated: z.boolean(),
    })
    .nullable(),
  done_check: z.string().nullable(),
  /** The effort the card's session runs at for its model (kuhy's Claude Code settings), beside the model picker. */
  effort: z.string().nullable(),
  error: z.string().nullable(),
  lesson: lesson.nullable(),
  live_check: liveCheck.nullable(),
  peer: peerThread.optional(),
  plan_md: z.string().nullable(),
  /** The session `session_id` continues after a handoff: the drawer shows its transcript above. */
  previous_session_id: z.string().nullable(),
  questions: z.array(question),
  resume_command: z.string().nullable(),
  self_check: selfCheck,
  /** The card's Claude Code session: the drawer shows its transcript (GET /api/sessions/<id>/transcript). */
  session_id: z.string().nullable(),
  skills_loaded: z.array(z.string()),
  stages: z.array(z.strictObject({ ended: epoch.nullable(), stage, started: epoch })),
  umbrella: umbrellaDetail.optional(),
  worktree: z.string().nullable(),
});

const usageWindow = z
  .strictObject({ resets_at: epoch, status: z.string(), utilization: z.number().min(0) })
  .nullable();

export const usage = z.strictObject({
  autonomy,
  cost: z.strictObject({
    oneshot_usd: usd.optional(),
    per_task: z.array(z.strictObject({ cost_usd: usd, id: runId, title: z.string() })),
    today_usd: usd,
    total_usd: usd,
  }),
  five_hour: usageWindow,
  free: free.optional(),
  generated_at: epoch,
  limit,
  nolimit: nolimit.optional(),
  overage: z.strictObject({ status: z.string(), using: z.boolean() }),
  seven_day: usageWindow,
});

export const version = z.strictObject({ build: z.string().min(1), version: z.string().min(1) });

export const postResponse = z.union([
  z.strictObject({ ok: z.literal(true), task: taskCard }),
  z.strictObject({ error: apiError, ok: z.literal(false) }),
]);

/** POST /api/settings/credits-fallback: request body and the 200 / error answers. */
export const creditsFallbackRequest = z.strictObject({ enabled: z.boolean() });
export const creditsFallbackResponse = z.union([
  z.strictObject({ credits, ok: z.literal(true) }),
  z.strictObject({ error: apiError, ok: z.literal(false) }),
]);

export const liveEvent = z.discriminatedUnion("type", [
  z.strictObject({
    at: epoch,
    kind: z.enum(["text", "tool", "result", "error", "system", "user"]),
    seq: z.number().int().min(1),
    text: z.string(),
    tool: z.string().nullable(),
    type: z.literal("activity"),
  }),
  z.strictObject({
    actions,
    column,
    current: z.string(),
    needs,
    stage: stage.nullable(),
    status,
    type: z.literal("stage"),
  }),
  z.strictObject({ cost_usd: usd, type: z.literal("cost") }),
  z.strictObject({ status, type: z.literal("done") }),
  z.strictObject({ message: peerMessage, type: z.literal("peer") }),
]);

export type Board = z.infer<typeof board>;
export type TaskDetail = z.infer<typeof taskDetail>;
export type Usage = z.infer<typeof usage>;
export type LiveEvent = z.infer<typeof liveEvent>;
export type ActivityEvent = Extract<LiveEvent, { type: "activity" }>;

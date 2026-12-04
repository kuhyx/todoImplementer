/** What a session left running outside it (jobs, units, CI of its pushes, errors it could not fix): the server's words, drawn as icons and counts. */
import { z } from "zod";

import { type IconName, icon } from "@/components/icons";
import { h } from "@/lib/dom";
import { getJson } from "@/lib/http";
import { sessionId } from "@/sessions/schemas";

export const STATE_URL = "/api/sessions/state";

const word = z.enum(["running", "done", "failed", "killed", "stopped", "unknown"]);
const ciState = z.enum(["success", "failure", "pending", "none", "unknown"]);

export const stateEntry = z.strictObject({
  ci: z.array(
    z.strictObject({
      branch: z.string(),
      repo: z.string(),
      runs: z.array(z.strictObject({ conclusion: z.string(), name: z.string(), status: z.string(), url: z.string() })),
      sha: z.string(),
      state: ciState,
    }),
  ),
  ci_state: ciState,
  error_count: z.number().int().min(0),
  errors: z.array(z.strictObject({ kind: z.enum(["billing", "permission", "archived"]), text: z.string(), tool: z.string(), ts: z.string() })),
  jobs: z.array(z.strictObject({ command: z.string(), id: z.string(), state: word, ts: z.string() })),
  running: z.number().int().min(0),
  units: z.array(z.strictObject({ name: z.string(), state: word })),
});

export const stateList = z.strictObject({
  probes: z.number().int().min(0),
  read_bytes: z.number().int().min(0),
  scan_ms: z.number().min(0),
  state: z.record(sessionId, stateEntry),
});

export type StateEntry = z.infer<typeof stateEntry>;
export type StateList = z.infer<typeof stateList>;
export type StateMap = ReadonlyMap<string, StateEntry>;

export const loadState = (): Promise<StateList> => getJson(STATE_URL, stateList);

export function toMap(list: StateList): StateMap {
  return new Map(Object.entries(list.state));
}

/** Accessible names only (textgate): the words live in `title` and `aria-label`. */
export const stateLabel = {
  billing: "billing error",
  ci: "CI of the pushed commit",
  ciFailure: "CI failed",
  ciNone: "no CI run for the commit",
  ciPending: "CI is running",
  ciSuccess: "CI passed",
  ciUnknown: "CI state unknown",
  errors: "errors the session could not fix",
  archived: "archived repository",
  job: "background job",
  permission: "permission denied",
  running: "still running",
  unit: "systemd unit",
} as const;

const CI_ICON: Record<StateEntry["ci_state"], IconName | null> = { failure: "failed", none: null, pending: "queued", success: "check", unknown: "question" };
const CI_LABEL: Record<StateEntry["ci_state"], string> = {
  failure: stateLabel.ciFailure,
  none: stateLabel.ciNone,
  pending: stateLabel.ciPending,
  success: stateLabel.ciSuccess,
  unknown: stateLabel.ciUnknown,
};
const KIND_ICON = { archived: "folder", billing: "tokens", permission: "lock" } as const;

function badge(glyph: IconName, name: string, data: string, count?: number): HTMLElement {
  const part = h("span", { attrs: { "aria-label": name, "data-state": data, role: "img", title: name }, class: "state-badge" });
  part.append(icon(glyph));
  if (count !== undefined) part.append(h("span", { class: "state-count", text: String(count) }));
  return part;
}

/** The compact table cell: running count, the newest push's CI mark, error count; empty when there is nothing to say. */
export function stateCell(entry: StateEntry | undefined): HTMLElement {
  const cell = h("td", { class: "col-state" });
  if (entry === undefined) return cell;
  if (entry.running > 0) cell.append(badge("running", `${String(entry.running)} ${stateLabel.running}`, "running", entry.running));
  const glyph = CI_ICON[entry.ci_state];
  if (glyph !== null) cell.append(badge(glyph, CI_LABEL[entry.ci_state], entry.ci_state));
  if (entry.error_count > 0) cell.append(badge("attention", `${String(entry.error_count)} ${stateLabel.errors}`, "errors", entry.error_count));
  return cell;
}

function line(glyph: IconName, name: string, ...parts: (HTMLElement | string)[]): HTMLElement {
  const mark = h("span", { attrs: { "aria-label": name, role: "img", title: name }, class: "state-kind" });
  mark.append(icon(glyph));
  return h("div", { class: "detail-line state-line" }, mark, ...parts);
}

/** The expanded list: each job and unit with its state, each pushed commit with its runs, each error kind first and then its own text. */
export function stateDetails(entry: StateEntry | undefined): HTMLElement[] {
  if (entry === undefined) return [];
  const lines: HTMLElement[] = [];
  for (const job of entry.jobs) lines.push(line("log", `${stateLabel.job}: ${job.state}`, h("code", { text: job.command || job.id }), badge(job.state === "running" ? "running" : "done", job.state, job.state)));
  for (const unit of entry.units) lines.push(line("gateway", `${stateLabel.unit}: ${unit.state}`, h("code", { text: unit.name }), badge(unit.state === "running" ? "running" : "done", unit.state, unit.state)));
  for (const push of entry.ci) {
    const glyph = CI_ICON[push.state] ?? "circle";
    const runs = push.runs.map((run) => h("a", { attrs: { "data-conclusion": run.conclusion, href: run.url, rel: "noreferrer", target: "_blank", title: `${run.name}: ${run.conclusion === "" ? run.status : run.conclusion}` }, class: "state-run", text: run.name }));
    lines.push(line(glyph, `${stateLabel.ci}: ${push.state}`, h("code", { attrs: { title: push.sha }, text: push.sha.slice(0, 12) }), ...runs));
  }
  for (const error of entry.errors) lines.push(line(KIND_ICON[error.kind], stateLabel[error.kind], h("code", { class: "state-error", text: error.text })));
  return lines;
}

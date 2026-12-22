/** The JSON Schema and the Zod mirror agree on the shared fixture and on the bodies the page sends. */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { contractValidator } from "#fixtures/contract-ajv";
import { entry, make, result, sessionList, sid, tool, transcriptPage } from "#fixtures/fixture-sessions";
import { modelLabel } from "@/sessions/models";
import { sessionList as listSchema, MODELS, mutationResult, transcript } from "@/sessions/schemas";

const shared: unknown = JSON.parse(readFileSync(join(import.meta.dirname, "..", "..", "..", "tests", "fixtures", "sessions.json"), "utf8"));
const ID = "11111111-2222-4333-8444-555555555555";

describe("contracts/sessions.schema.json", () => {
  it("accepts the shared fixture in both validators", () => {
    expect(contractValidator("sessions")(shared)).toBe(true);
    expect(listSchema.safeParse(shared).success).toBe(true);
  });

  it("accepts what the page's own fixtures carry", () => {
    expect(contractValidator("sessions")(sessionList())).toBe(true);
    expect(contractValidator("sessions", "result")(result())).toBe(true);
    expect(mutationResult.safeParse(result()).success).toBe(true);
  });

  it("accepts the talk fields of a row: continuation, turn, waiting, send and stop", () => {
    const turn = { ended: 2, origin: "web", reason: "Prompt is too long", started: 1, state: "failed" } as const;
    const list = sessionList([
      make(1, { continues: { id: sid(2), title: "root" }, name: `cont-auto-${sid(2)}`, turn, waiting: true }),
      make(2, { continued_by: { id: sid(1), title: "root" }, model: null, send_ok: false, send_reason: "it went on in root", stop_ok: true }),
    ]);
    expect(contractValidator("sessions")(list)).toBe(true);
    expect(listSchema.safeParse(list).success).toBe(true);
    const bad = sessionList([make(1, { turn: { ...turn, state: "lost" as "failed" } })]);
    expect(contractValidator("sessions")(bad)).toBe(false);
    expect(listSchema.safeParse(bad).success).toBe(false);
  });

  it("accepts a mutation result naming the session the turn runs in", () => {
    const answer = result({ session: sid(3) });
    expect(contractValidator("sessions", "result")(answer)).toBe(true);
    expect(mutationResult.safeParse(answer).success).toBe(true);
    const old: Record<string, unknown> = { ...answer };
    delete old.session;
    expect(contractValidator("sessions", "result")(old)).toBe(false);
    expect(mutationResult.safeParse(old).success).toBe(false);
  });

  it("accepts the page's transcript fixtures in both validators, and rejects the same bad page", () => {
    const pages = [
      transcriptPage(1),
      transcriptPage(1, { entries: [tool("a", { agent: true, cut: true, error: true, name: "Agent" }), entry({ id: "a", kind: "result", output: "late", text: "" })], more: true, running: true }),
    ];
    for (const page of pages) {
      expect(contractValidator("sessions", "transcript")(page)).toBe(true);
      expect(transcript.safeParse(page).success).toBe(true);
    }
    const bad = transcriptPage(1, { entries: [entry({ kind: "thinking" as "reply" })] });
    expect(contractValidator("sessions", "transcript")(bad)).toBe(false);
    expect(transcript.safeParse(bad).success).toBe(false);
  });

  it("takes any family id in new_body, the built-in models too", () => {
    for (const model of [...MODELS.map((m) => m.id), "claude-opus-5-5", "claude-opus-6-0"]) expect(contractValidator("sessions", "new_body")({ model, repo: "kuhyx/demo", text: "hi" })).toBe(true);
    expect(contractValidator("sessions", "new_body")({ model: "gpt-5", repo: "kuhyx/demo", text: "hi" })).toBe(false);
  });

  it("labels any family id as the server does", () => {
    expect(modelLabel("claude-opus-5-6")).toBe("Opus 5.6");
    expect(modelLabel("claude-haiku-6")).toBe("Haiku 6");
    expect(modelLabel("claude-sonnet-5-6-20261201")).toBe("Sonnet 5.6");
    expect(modelLabel("gpt-5")).toBe("gpt-5");
  });

  it("rejects the same bad list in both validators", () => {
    const bad = { ...(shared as object), sessions: [{ id: "not-a-uuid" }] };
    expect(contractValidator("sessions")(bad)).toBe(false);
    expect(listSchema.safeParse(bad).success).toBe(false);
  });

  it.each([
    ["resume_body", { id: ID }, true],
    ["resume_body", { ids: [ID, ID, ID, ID, ID] }, true],
    ["resume_body", { ids: [ID, ID, ID, ID, ID, ID] }, false],
    ["resume_body", {}, false],
    ["mark_body", { ids: [ID], mark: null }, true],
    ["mark_body", { id: ID, mark: "done" }, true],
    ["mark_body", { id: ID }, false],
    ["delete_body", { id: ID, ids: [ID] }, false],
    ["delete_body", { ids: [ID] }, true],
    ["handoff_body", { id: ID }, true],
    ["handoff_body", { ids: [ID], repos: { [ID]: "kuhyx/demo" } }, true],
    ["handoff_body", { ids: [ID, ID, ID, ID, ID, ID] }, false],
    ["handoff_body", { id: ID, repos: { [ID]: "no slash" } }, false],
    ["send_body", { id: ID, text: "now say ping" }, true],
    ["send_body", { id: ID, images: [{ upload: "e".repeat(32) }], text: "[Image #1] colour?" }, true],
    ["send_body", { id: ID, text: "" }, false],
    ["send_body", { id: ID, model: "claude-opus-5-5", text: "hi" }, false],
    ["new_body", { model: "claude-sonnet-5-5", repo: "kuhyx/todoImplementer", text: "pong" }, true],
    ["new_body", { images: [{ upload: "e".repeat(32) }], model: "claude-sonnet-5-5", repo: "kuhyx/todoImplementer", text: "pong" }, true],
    ["new_body", { model: "claude-sonnet-5-5", repo: "todoImplementer", text: "pong" }, false],
    ["new_body", { repo: "kuhyx/todoImplementer", text: "pong" }, false],
    ["stop_body", { id: ID }, true],
    ["stop_body", { ids: [ID] }, false],
  ])("%s %j is %s", (def, body, valid) => {
    expect(contractValidator("sessions", def)(body)).toBe(valid);
  });
});

/** The task drawer in the session drawer's format (kuhy, 2026-12-14: every card in one format). */
import { describe, expect, it, vi } from "vitest";

import type { Action } from "@/lib/schemas-common";

import { card, env, open, q, useDrawerHarness } from "@/test/drawer-harness";
import { makeDetail } from "@/test/fixture-detail";
import { settle } from "@/test/net";

useDrawerHarness();

const SESSION = "0b1c2d3e-0000-4000-8000-000000000000";
const REPLY = { agent: false, cut: false, error: false, id: null, input: null, kind: "reply", name: null, output: null, text: "All four steps are in.", ts: null };
const TRANSCRIPT = { [`GET /api/sessions/${SESSION}/transcript`]: () => ({ end: 10, entries: [REPLY], id: SESSION, more: false, running: false, start: 0 }) };
const posts = (): string[] => env.stub.calls.filter((call) => call.init?.method === "POST").map((call) => call.url);
const lastBody = (): unknown => JSON.parse(String(env.stub.calls.findLast((call) => call.init?.method === "POST")?.init?.body));

describe("task drawer", () => {
  it("shows the title, one meta line and the transcript of the card's session", async () => {
    const c = card("working");
    await open(c, TRANSCRIPT);
    await settle(0);
    expect(q("#drawer-title").textContent).toBe(c.title);
    expect(q(".drawer-head .card-meta").textContent).toContain("Working");
    expect(q(`[data-transcript="${SESSION}"]`).textContent).toContain("All four steps are in.");
    expect(document.querySelector(".tabs, [role=tablist]")).toBeNull();
  });

  it("a card with no session shows its note and its pickers instead of the message box", async () => {
    const model: Action = { choices: [{ id: "a", label: "Opus" }, { id: "b", label: "Sonnet" }], enabled: true, id: "model", label: "Model", reason: null, value: "b" };
    const c = { ...card("backlog"), actions: [{ enabled: true, id: "start", label: "Start", reason: null } as Action, model] };
    await open(c, { [`GET /api/task/${c.id}`]: () => ({ ...makeDetail(c), body: "Fix the **height**" }) });
    expect(q(".note-body strong").textContent).toBe("height");
    expect(document.querySelector("textarea[name=send]")).toBeNull();
    expect(q<HTMLSelectElement>('select[data-action="model"]').value).toBe("b");
    expect(q(".drawer-head .card-meta").textContent).not.toContain("Sonnet"); // the picker shows it (kuhy, 2026-12-16)
    q<HTMLButtonElement>('[data-action="start"]').click();
    await settle(0);
    expect(posts()).toEqual([`/api/task/${c.id}/start`]);
  });

  it("an effort picker sits beside the model one, and a pick posts {effort} and names it (kuhy, 2026-12-20, b5c887e4-0)", async () => {
    const model: Action = { choices: [{ id: "a", label: "Opus" }], enabled: true, id: "model", label: "Model", reason: null, value: "a" };
    const effort: Action = { choices: [{ id: "high", label: "high" }, { id: "max", label: "max" }], enabled: true, id: "effort", label: "Effort", reason: null, value: "high" };
    const c = { ...card("backlog"), actions: [model, effort] };
    await open(c, { [`POST /api/task/${c.id}/effort`]: () => ({ ok: true, task: c }) });
    const select = q<HTMLSelectElement>('select[data-action="effort"]');
    expect(select.value).toBe("high");
    select.value = "max";
    select.dispatchEvent(new Event("change"));
    await settle(0);
    expect(posts()).toEqual([`/api/task/${c.id}/effort`]);
    expect(lastBody()).toEqual({ effort: "max" });
    expect(q(".session-note").textContent).toBe("Effort: max");
  });

  it("a running card keeps its model picker beside Send, and a pick posts it (7d988c9f-0)", async () => {
    const model: Action = { choices: [{ id: "claude-opus-5-5", label: "Opus" }, { id: "claude-sonnet-5-5", label: "Sonnet" }], enabled: true, id: "model", label: "Model", reason: null, value: "claude-sonnet-5-5" };
    const send: Action = { enabled: true, id: "send", label: "Send to Claude", reason: null };
    const c = { ...card("working"), actions: [send, model] };
    await open(c, TRANSCRIPT);
    await settle(0);
    expect(q("textarea[name=send]")).not.toBeNull();
    const select = q<HTMLSelectElement>('.drawer-send select[data-action="model"]');
    expect(select.value).toBe("claude-sonnet-5-5");
    select.value = "claude-opus-5-5";
    select.dispatchEvent(new Event("change"));
    await settle(0);
    expect(posts()).toEqual([`/api/task/${c.id}/model`]);
  });

  it("draws every action in the bar and a disabled one carries the server's reason", async () => {
    const c = { ...card("working"), actions: [...card("working").actions, { enabled: true, id: "wont", label: "Won't do", reason: null } as Action, { enabled: false, id: "open", label: "Open in terminal", reason: "it has no terminal" } as Action] };
    await open(c, TRANSCRIPT);
    const openButton = q<HTMLButtonElement>('.drawer-bar [data-action="open"]');
    expect(openButton.getAttribute("aria-disabled")).toBe("true");
    expect(openButton.title).toBe("it has no terminal");
    openButton.click(); // af6bcade-0: a click on a refused action says why and posts nothing
    await settle(0);
    expect(q(".drawer-bar .session-note").textContent).toBe("Open in terminal: it has no terminal");
    expect(env.stub.calls.filter((call) => call.init?.method === "POST")).toEqual([]);
    expect(q('.drawer-bar [data-action="copy-resume"]')).not.toBeNull();
    expect(q('.drawer-bar [data-action="cancel"]').getAttribute("aria-label")).toBe("Cancel run");
    expect(q(".drawer-bar [data-close]")).not.toBeNull();
    expect(document.querySelectorAll('.drawer-bar [data-action="cancel"], .drawer-bar [data-action="wont"]')).toHaveLength(1);
  });

  it("Done and Delete ask with a first click and post on the second", async () => {
    const done: Action = { confirm: true, enabled: true, id: "done-manually", label: "Done manually", reason: null };
    const c = { ...card("working"), actions: [...card("working").actions, done] };
    await open(c, { ...TRANSCRIPT, [`POST /api/task/${c.id}/done-manually`]: () => ({ ok: true, task: c }) });
    q<HTMLButtonElement>('[data-action="done-manually"]').click();
    await settle(0);
    expect(posts()).toEqual([]);
    expect(q('[data-action="done-manually"]').textContent).toBe("Confirm done");
    q<HTMLButtonElement>('[data-action="done-manually"]').click();
    await settle(0);
    expect(posts()).toEqual([`/api/task/${c.id}/done-manually`]);
    q<HTMLButtonElement>('[data-action="cancel"]').click();
    await settle(0);
    expect(q('[data-action="cancel"]').dataset.armed).toBe("true");
  });

  it("Send posts the message into the card's session and clears the box", async () => {
    const c = card("working");
    let body = "";
    await open(c, { ...TRANSCRIPT, [`POST /api/task/${c.id}/send`]: (init: RequestInit) => { body = String(init.body); return { ok: true, task: c }; } });
    const box = q<HTMLTextAreaElement>("textarea[name=send]");
    box.value = "also fix the header";
    q<HTMLButtonElement>('.drawer-send [data-action="send"]').click();
    await settle(0);
    expect(JSON.parse(body)).toEqual({ text: "also fix the header" });
    expect(box.value).toBe("");
  });

  it("has no top bar: title, status, repo and every action share the bottom line, Send is an arrow under it (kuhy, 2026-12-16)", async () => {
    const c = card("working");
    await open(c, TRANSCRIPT);
    await settle(0);
    const line = q(".drawer-send .drawer-bar");
    expect(line.querySelector("#drawer-title")?.textContent).toBe(c.title);
    expect(line.querySelector("[data-close]")).not.toBeNull();
    expect(document.querySelector(".drawer > .drawer-bar")).toBeNull();
    const arrow = q<HTMLButtonElement>(".send-line [data-send]");
    expect(arrow.getAttribute("aria-label")).toBe("Send");
    expect(arrow.textContent).toBe("");
    expect(q<HTMLTextAreaElement>("textarea[name=send]").rows).toBe(1);
  });

  it("puts a repo card's parts behind the Details toggle", async () => {
    const part = { edit: { enabled: true, reason: null }, id: "aaaa1111-0", state: "todo", steps: null, title: "Part one" } as const;
    const c = { ...card("working"), parts: [part] };
    await open(c, TRANSCRIPT);
    await settle(0);
    const more = q(".drawer-more");
    expect(more.hidden).toBe(true);
    q<HTMLButtonElement>("[data-details]").click();
    expect(more.hidden).toBe(false);
    expect(more.textContent).toContain("Part one");
  });

  it("Escape closes the drawer", async () => {
    await open(card("working"), TRANSCRIPT);
    q(".drawer").dispatchEvent(new KeyboardEvent("keydown", { bubbles: true, key: "Escape" }));
    expect(env.drawer.hidden).toBe(true);
  });

  it("after a handoff it shows the session the card's one continues above it, on a fresh open and on a swap", async () => {
    const EARLIER = "0b1c2d3e-0000-4000-8000-00000000000e";
    const NEXT = "0b1c2d3e-0000-4000-8000-00000000000f";
    const page = (id: string, text: string) => () => ({ end: 10, entries: [{ ...REPLY, text }], id, more: false, running: false, start: 0 });
    const c = card("working");
    let detail = { ...makeDetail(c), previous_session_id: EARLIER };
    await open(c, {
      ...TRANSCRIPT,
      [`GET /api/sessions/${EARLIER}/transcript`]: page(EARLIER, "sent just before the handoff"),
      [`GET /api/sessions/${NEXT}/transcript`]: page(NEXT, "the next one"),
      [`GET /api/task/${c.id}`]: () => detail,
    });
    await settle(0);
    const shown = (): string[] => [...document.querySelectorAll<HTMLElement>("[data-transcript]")].filter((t) => !t.hidden).map((t) => t.dataset.transcript ?? "");
    expect(shown()).toEqual([EARLIER, SESSION]);
    expect(q(`[data-transcript="${EARLIER}"]`).textContent).toContain("sent just before the handoff");
    detail = { ...detail, previous_session_id: SESSION, session_id: NEXT };
    await vi.advanceTimersByTimeAsync(5000);
    await settle(0);
    expect(shown()).toEqual([SESSION, NEXT]);
    expect(q(`[data-transcript="${SESSION}"]`).textContent).toContain("All four steps are in.");
  });
});

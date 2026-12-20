/** Done when: a card Start refuses for having no done line shows the input for it first (56478566-0). */
import { describe, expect, it } from "vitest";

import type { Action } from "@/lib/schemas-common";

import { card, env, open, q, useDrawerHarness } from "@/test/drawer-harness";
import { makeDetail } from "@/test/fixture-detail";
import { settle } from "@/test/net";

useDrawerHarness();

const NO_DONE = "note has no done line (Done:, Goal:, Success:, Verify: or - [ ])";
const posts = (): string[] => env.stub.calls.filter((call) => call.init?.method === "POST").map((call) => call.url);

describe("Done when", () => {
  it("shows the input beside the disabled Start and posts the text; a blank one posts nothing", async () => {
    const start: Action = { enabled: false, id: "start", label: "Start", reason: NO_DONE };
    const done: Action = { enabled: true, id: "done-when", label: "Done when", reason: null };
    const c = { ...card("yours"), actions: [start, done] };
    const ready = { ...c, actions: [{ ...start, enabled: true, reason: null }] };
    let body = "";
    await open(c, {
      [`GET /api/task/${c.id}`]: () => makeDetail(body === "" ? c : ready),
      [`POST /api/task/${c.id}/done-when`]: (init: RequestInit) => {
        body = String(init.body);
        return { ok: true, task: ready };
      },
    });
    const startButton = q<HTMLButtonElement>('.drawer-bar [data-action="start"]');
    expect(startButton.title).toBe(NO_DONE);
    startButton.click(); // af6bcade-0: "I click start but nothing happens"
    await settle(0);
    expect(q(".drawer-bar .session-note").textContent).toBe(`Start: ${NO_DONE}`);
    expect(document.querySelector('.drawer-bar [data-action="done-when"]')).toBeNull();
    const box = q<HTMLTextAreaElement>(".drawer-send textarea[name=done-when]");
    expect(document.activeElement).toBe(box); // kuhy, 2026-12-20: the refused Start goes to the input
    q<HTMLButtonElement>('.drawer-send [data-action="done-when"]').click();
    await settle(0);
    expect(posts()).toEqual([]);
    box.value = "the board uses the materia look";
    q<HTMLButtonElement>('.drawer-send [data-action="done-when"]').click();
    await settle(0);
    expect(posts()).toEqual([`/api/task/${c.id}/done-when`]);
    expect(JSON.parse(body)).toEqual({ text: "the board uses the materia look" });
    expect(document.querySelector("textarea[name=done-when]")).toBeNull();
    expect(q<HTMLButtonElement>('.drawer-bar [data-action="start"]').getAttribute("aria-disabled")).toBe("false");
  });
});

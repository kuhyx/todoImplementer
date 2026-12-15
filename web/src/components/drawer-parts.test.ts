/** A repo card's drawer lists its parts with a pen each again (856c0f0a; kuhy, 2026-12-15: "fix it"). */
import { describe, expect, it } from "vitest";

import type { RepoPart, TaskCard } from "@/lib/schemas-common";

import { card, env, open, q, useDrawerHarness } from "@/test/drawer-harness";
import { makeDetail } from "@/test/fixture-detail";
import { settle } from "@/test/net";

useDrawerHarness();

const OPEN = { enabled: true, reason: null } as const;
const PARTS: RepoPart[] = [
  { body: "old text", edit: OPEN, id: "aaaa1111-0", state: "todo", steps: null, title: "Old title" },
  { body: "done text", edit: { enabled: false, reason: "ticked: Ship closes it" }, id: "aaaa1111-1", state: "done", steps: null, title: "Shipped" },
];
const withParts = (parts: RepoPart[]): TaskCard => ({ ...card("backlog"), parts });
const SHOWN = '[data-parts-detail] li[data-id="aaaa1111-0"] .p-title';
const posts = (): { body: unknown; url: string }[] =>
  env.stub.calls.filter((call) => call.init?.method === "POST").map((call) => ({ body: JSON.parse(call.init?.body as string) as unknown, url: call.url }));

describe("drawer parts", () => {
  it("shows a pen per part, a locked one with the server's reason", async () => {
    const c = withParts(PARTS);
    await open(c, { [`GET /api/task/${c.id}`]: () => makeDetail(c) });
    expect(q<HTMLButtonElement>('[data-part-edit="aaaa1111-0"]').disabled).toBe(false);
    const locked = q<HTMLButtonElement>('[data-part-edit="aaaa1111-1"]');
    expect(locked.disabled).toBe(true);
    expect(locked.title).toBe("ticked: Ship closes it");
    expect(document.querySelector("[data-part-form]")).toBeNull();
  });

  it("prefills the form, shows the new title at once, posts the edit and closes on the server's answer", async () => {
    const c = withParts(PARTS);
    const saved = withParts([{ ...PARTS[0]!, body: "new text", title: "New title" }, PARTS[1]!]);
    await open(c, {
      [`GET /api/task/${c.id}`]: () => makeDetail(posts().length > 0 ? saved : c),
      [`POST /api/task/${c.id}/part-edit`]: async () => {
        await new Promise((resolve) => setTimeout(resolve, 1500));
        return { ok: true, task: saved };
      },
    });
    q('[data-part-edit="aaaa1111-0"]').click();
    const title = q<HTMLInputElement>('[name="part-title-aaaa1111-0"]');
    const body = q<HTMLTextAreaElement>('[name="part-body-aaaa1111-0"]');
    expect([title.value, body.value]).toEqual(["Old title", "old text"]);
    title.value = "New title";
    body.value = "new text";
    q('[data-part-save="aaaa1111-0"]').click();
    expect(q(SHOWN).textContent).toBe("New title");
    expect(q<HTMLInputElement>('[name="part-title-aaaa1111-0"]').disabled).toBe(true);
    await settle(1000);
    expect(q("[data-part-form]").textContent).toContain("aaaa1111-0"); // the loader names the wait
    await settle(600);
    expect(posts()).toEqual([{ body: { body: "new text", part: "aaaa1111-0", title: "New title" }, url: `/api/task/${c.id}/part-edit` }]);
    expect(document.querySelector("[data-part-form]")).toBeNull();
    expect(q(SHOWN).textContent).toBe("New title");
  });

  it("a refusal keeps the form and the draft; a card with no parts shows no list", async () => {
    const c = withParts(PARTS);
    await open(c, { [`GET /api/task/${c.id}`]: () => makeDetail(c), [`POST /api/task/${c.id}/part-edit`]: () => ({ error: { code: "conflict", message: "section moved" }, ok: false }) });
    q('[data-part-edit="aaaa1111-0"]').click();
    q<HTMLTextAreaElement>('[name="part-body-aaaa1111-0"]').value = "kept";
    q('[data-part-save="aaaa1111-0"]').click();
    await settle(0);
    expect(q<HTMLTextAreaElement>('[name="part-body-aaaa1111-0"]').value).toBe("kept");
    expect(document.body.textContent).toContain("section moved");
    const plain = card("backlog");
    await open(plain, { [`GET /api/task/${plain.id}`]: () => makeDetail(plain) });
    expect(document.querySelector("[data-parts-detail]")).toBeNull();
  });
});

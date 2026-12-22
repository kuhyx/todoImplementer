/** Talking to a session from the page: the row's continue, turn and waiting glyphs, the prompt box, stop and the continuation link ("new session": talk-new.test.ts). */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { make, result, sid, transcriptPage } from "#fixtures/fixture-sessions";
import { image } from "#fixtures/newtask";
import { click, flush, install, mount, q, uninstall } from "#fixtures/sessions-harness";
import { MAX_SEND_IMAGES } from "@/sessions/compose";

beforeEach(() => {
  install();
  let made = 0;
  URL.createObjectURL = vi.fn(() => `blob:${String(++made)}`);
  URL.revokeObjectURL = vi.fn();
});
afterEach(uninstall);

const row = (n: number): string => `tr[data-id="${sid(n)}"]`;
const TX1 = `GET /api/sessions/${sid(1)}/transcript`;
const UPLOAD = "e".repeat(32);

async function expand(app: Element, n: number): Promise<HTMLElement> {
  await click(q(app, `${row(n)} .title-btn`));
  return q(app, `${row(n)} + .detail-row`);
}

async function type(box: HTMLTextAreaElement, text: string): Promise<void> {
  box.value = text;
  box.dispatchEvent(new Event("input", { bubbles: true }));
  await flush();
}

describe("the row", () => {
  it("[C1] shows a continuation under the root title with a continue glyph, and its own cont-auto name in the details", async () => {
    const rows = [make(1, { continues: { id: sid(2), title: "Fix the login" }, name: `cont-auto-${sid(2)}`, title: "Fix the login" }), make(2)];
    const { app } = await mount("", { rows });
    expect(q(app, `${row(1)} .title-btn`).textContent).toBe("Fix the login");
    expect(q(app, `${row(1)} [data-turn="continues"]`).title).toBe("continues an earlier session");
    expect(app.querySelector(`${row(2)} [data-turn="continues"]`)).toBeNull();
    const detail = await expand(app, 1);
    expect(q(detail, "[data-name]").textContent).toBe(`cont-auto-${sid(2)}`);
  });

  it("[C2][C4][C9] shows a page turn running, one waiting for kuhy, and a failed one with its reason as the title", async () => {
    const turn = { ended: null, origin: "web", reason: null, started: 1, state: "running" } as const;
    const rows = [
      make(1, { turn }),
      make(2, { turn: { ...turn, ended: 2, state: "ended" }, waiting: true }),
      make(3, { turn: { ...turn, ended: 2, reason: "Prompt is too long", state: "failed" } }),
    ];
    const { app } = await mount("", { rows });
    expect(q(app, `${row(1)} [data-turn="running"]`).getAttribute("aria-label")).toBe("a turn from the phone or the page runs");
    expect(q(app, row(2)).dataset.waiting).toBe("");
    expect(q(app, `${row(2)} [data-turn="waiting"]`).title).toContain("waiting for you");
    expect(q(app, `${row(3)} [data-turn="failed"]`).title).toBe("Prompt is too long");
    expect(app.querySelector(`${row(3)} [data-turn="waiting"]`)).toBeNull();
  });
});

describe("the prompt box", () => {
  it("[C5] shows the last model as a read-only chip and no model picker", async () => {
    const { app } = await mount();
    const detail = await expand(app, 1);
    expect(q(detail, ".model-chip").textContent).toBe("Opus 5.5");
    expect(q(detail, ".model-chip").title).toBe("the session's last model: a send runs on it");
    expect(detail.querySelector(".model-picker, [data-model]")).toBeNull();
  });

  it("[C7] keeps send disabled with the server's reason as its tooltip and sends nothing", async () => {
    const harness = await mount("", { rows: [make(1, { send_ok: false, send_reason: "open in a terminal on the PC" })] });
    const detail = await expand(harness.app, 1);
    await type(q(detail, "textarea"), "now say ping");
    const send = q(detail, '[data-compose="send"]');
    expect(send.getAttribute("aria-disabled")).toBe("true");
    expect(send.title).toBe("open in a terminal on the PC");
    await click(send);
    expect(harness.posts()).toEqual([]);
  });

  it("names why an empty prompt cannot go", async () => {
    const { app } = await mount();
    const detail = await expand(app, 1);
    expect(q(detail, '[data-compose="send"]').title).toBe("type a prompt first");
    await type(q(detail, "textarea"), "hi");
    expect(q(detail, '[data-compose="send"]').getAttribute("aria-disabled")).toBe("false");
    expect(q(detail, '[data-compose="send"]').title).toBe("send to this session");
  });

  it("[C5] sends {id, text} with the token, clears the box, opens the transcript and follows the turn", async () => {
    const harness = await mount("", {
      routes: {
        "POST /api/sessions/send": () => {
          harness.rows[0] = make(1, { send_ok: false, send_reason: "a turn is already running", stop_ok: true, turn: { ended: null, origin: "web", reason: null, started: 1, state: "running" } });
          return result({ session: sid(1), summary: "sent" });
        },
        [TX1]: () => transcriptPage(1, { running: true }),
      },
    });
    const detail = await expand(harness.app, 1);
    const box = q<HTMLTextAreaElement>(detail, "textarea");
    await type(box, "now say ping");
    await click(q(detail, '[data-compose="send"]'));
    expect(harness.posts()).toEqual([{ body: { id: sid(1), text: "now say ping" }, headers: { "Content-Type": "application/json", "X-Todoimpl-Token": "tok" }, url: "/api/sessions/send" }]);
    expect(box.value).toBe("");
    const panel = q(harness.app, `[data-transcript="${sid(1)}"]`);
    expect(panel.hidden).toBe(false);
    expect(q(harness.app, `[data-transcript-toggle="${sid(1)}"]`).getAttribute("aria-expanded")).toBe("true");
    expect(panel.querySelectorAll(".tx-list > li")).toHaveLength(3);
    // C6: the fresh row disables send with the running reason and offers stop.
    const send = q(harness.app, '[data-compose="send"]');
    expect(send.title).toBe("a turn is already running");
    expect(q(harness.app, '[data-compose="stop"]').hidden).toBe(false);
  });

  it("[C2] uploads an attached image once and sends it as an {upload} ref", async () => {
    const harness = await mount("", {
      routes: {
        "POST /api/sessions/send": () => result({ session: sid(1) }),
        "POST /api/upload": () => ({ ok: true, upload: { id: UPLOAD, name: "red.png", size: 2 } }),
        [TX1]: () => transcriptPage(1),
      },
    });
    const detail = await expand(harness.app, 1);
    const input = q<HTMLInputElement>(detail, "input[type=file]");
    Object.defineProperty(input, "files", { configurable: true, value: [image("red.png")] });
    input.dispatchEvent(new Event("change", { bubbles: true }));
    await flush();
    const box = q<HTMLTextAreaElement>(detail, "textarea");
    expect(box.value).toContain("[Image #1]");
    await type(box, `${box.value.trim()} what colour?`);
    await click(q(detail, '[data-compose="send"]'));
    const posts = harness.stub.calls.filter((call) => call.init?.method === "POST");
    expect(posts.map((post) => post.url)).toEqual(["/api/upload", "/api/sessions/send"]);
    expect(JSON.parse(posts[1]?.init?.body as string)).toEqual({ id: sid(1), images: [{ upload: UPLOAD }], text: "[Image #1] what colour?" });
    expect(detail.querySelectorAll(".send-images li")).toHaveLength(0);
    expect(MAX_SEND_IMAGES).toBe(20);
  });

  it("keeps the prompt and shows the server's refusal as a lock with its words", async () => {
    const harness = await mount("", { routes: { "POST /api/sessions/send": () => result({ ok: false, refused: true, session: sid(1), summary: "3 phone turns already running" }) } });
    const detail = await expand(harness.app, 1);
    await type(q(detail, "textarea"), "hi");
    await click(q(detail, '[data-compose="send"]'));
    expect(q<HTMLTextAreaElement>(detail, "textarea").value).toBe("hi");
    expect(q(detail, ".compose .outcome").dataset.kind).toBe("refused");
    expect(q(detail, ".compose .outcome").title).toBe("3 phone turns already running");
  });

  it("shows a loader naming the send POST once it waits 1 s", async () => {
    const harness = await mount("", { routes: { "POST /api/sessions/send": () => new Promise(() => {}) } });
    const detail = await expand(harness.app, 1);
    await type(q(detail, "textarea"), "hi");
    await click(q(detail, '[data-compose="send"]'));
    expect(detail.querySelector(".loader")).toBeNull();
    expect(q(detail, '[data-compose="send"]').title).toBe("sending…");
    await vi.advanceTimersByTimeAsync(1000);
    expect(q(detail, ".compose .loader").textContent).toContain("POST /api/sessions/send");
  });

  it("[C6] offers stop only while a page turn runs, and stop posts {id}", async () => {
    const harness = await mount("", {
      routes: { "POST /api/sessions/stop": () => result({ session: sid(1) }), [TX1]: () => transcriptPage(1) },
      rows: [make(1, { send_ok: false, send_reason: "a turn is already running", stop_ok: true }), make(2)],
    });
    const detail = await expand(harness.app, 1);
    await click(q(detail, '[data-compose="stop"]'));
    expect(harness.posts()).toEqual([expect.objectContaining({ body: { id: sid(1) }, url: "/api/sessions/stop" })]);
    const other = await expand(harness.app, 2);
    expect(q(other, '[data-compose="stop"]').hidden).toBe(true);
  });

  it("[C7] links a continuing session to the one it went on in, and the link expands that row", async () => {
    const rows = [make(1, { continued_by: { id: sid(2), title: "Fix the login" }, send_ok: false, send_reason: "it went on in Fix the login" }), make(2)];
    const { app } = await mount("", { rows });
    const detail = await expand(app, 1);
    const link = q(detail, "[data-continuation]");
    expect(link.title).toBe("went on in Fix the login: open it");
    expect(link.textContent).toBe("Fix the login");
    await click(link);
    expect(q(app, `${row(2)} .title-btn`).getAttribute("aria-expanded")).toBe("true");
    expect(q(app, `${row(2)} + .detail-row [data-compose="send"]`)).not.toBeNull();
  });

  it("[C3][C4] opens the transcript from the expanded row and closes it again", async () => {
    const harness = await mount("", { routes: { [TX1]: () => transcriptPage(1) } });
    await expand(harness.app, 1);
    const toggle = q(harness.app, `[data-transcript-toggle="${sid(1)}"]`);
    expect(harness.stub.calls.some((call) => call.url.includes("/transcript"))).toBe(false);
    await click(toggle);
    expect(toggle.getAttribute("aria-expanded")).toBe("true");
    expect(q(harness.app, `[data-transcript="${sid(1)}"]`).hidden).toBe(false);
    await click(toggle);
    expect(q(harness.app, `[data-transcript="${sid(1)}"]`).hidden).toBe(true);
  });

  it("keeps the panel (typed prompt, open transcript) across a list redraw", async () => {
    const harness = await mount("", { routes: { [TX1]: () => transcriptPage(1) } });
    const detail = await expand(harness.app, 1);
    q<HTMLTextAreaElement>(detail, "textarea").value = "half typed";
    await click(q(harness.app, `[data-transcript-toggle="${sid(1)}"]`));
    harness.rows[1] = make(2, { title: "renamed" });
    await vi.advanceTimersByTimeAsync(10_000);
    await flush();
    expect(q(harness.app, `${row(2)} .title-btn`).textContent).toBe("renamed");
    expect(q<HTMLTextAreaElement>(harness.app, `${row(1)} + .detail-row textarea`).value).toBe("half typed");
    expect(q(harness.app, `[data-transcript="${sid(1)}"]`).hidden).toBe(false);
  });
});

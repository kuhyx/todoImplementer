/** "New session" on the sessions page: repo and model pickers, the POST, its loader and a refusal. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { make, result, sid, transcriptPage } from "#fixtures/fixture-sessions";
import { click, flush, install, mount, q, qa, uninstall } from "#fixtures/sessions-harness";

beforeEach(() => {
  install();
});
afterEach(uninstall);

const NEW_ROW = `tr[data-id="${sid(9)}"]`;

async function type(box: HTMLTextAreaElement, text: string): Promise<void> {
  box.value = text;
  box.dispatchEvent(new Event("input", { bubbles: true }));
  await flush();
}

describe("new session", () => {
  const board = { "GET /api/board": () => ({ repos: ["kuhyx/todoImplementer", "kuhyx/utils"] }) };

  it("[C2] picks one repo of the board's and a model (the board's default first), then posts {repo, model, text} and opens the new row", async () => {
    const harness = await mount("", {
      routes: {
        ...board,
        [`GET /api/sessions/${sid(9)}/transcript`]: () => transcriptPage(9, { running: true }),
        "POST /api/sessions/new": () => {
          harness.rows.unshift(make(9, { group: 3, status: "running", turn: { ended: null, origin: "web", reason: null, started: 1, state: "running" } }));
          return result({ session: sid(9), summary: "started" });
        },
      },
    });
    const { app } = harness;
    await click(q(app, '[data-new-session="open"]'));
    const panel = q(app, ".ns-panel");
    expect(panel.hidden).toBe(false);
    expect(qa(panel, "[data-repo]").map((chip) => chip.dataset.repo)).toEqual(["kuhyx/todoImplementer", "kuhyx/utils"]);
    expect(qa(panel, "[data-scope]").every((chip) => chip.hidden)).toBe(true);
    expect(q(panel, '[aria-pressed="true"][data-model]').dataset.model).toBe("claude-sonnet-5-6");
    const create = q(panel, '[data-new-session="create"]');
    expect(create.title).toBe("pick a repo");
    await click(q(panel, '[data-repo="kuhyx/todoImplementer"]'));
    expect(create.title).toBe("type a prompt first");
    await click(q(panel, '[data-model="claude-opus-5-6"]'));
    await type(q(panel, "textarea"), "reply with the word pong");
    expect(create.getAttribute("aria-disabled")).toBe("false");
    await click(create);
    expect(harness.posts().at(-1)).toEqual(expect.objectContaining({ body: { model: "claude-opus-5-6", repo: "kuhyx/todoImplementer", text: "reply with the word pong" }, url: "/api/sessions/new" }));
    expect(panel.hidden).toBe(true);
    expect(q(app, `${NEW_ROW} .title-btn`).getAttribute("aria-expanded")).toBe("true");
    expect(q(app, `${NEW_ROW} [data-turn="running"]`)).not.toBeNull();
    expect(q(app, `[data-transcript="${sid(9)}"]`).hidden).toBe(false);
    expect(harness.stub.calls.some((call) => call.url === `/api/sessions/${sid(9)}/transcript`)).toBe(true);
  });

  it("asks for one repo when two are picked", async () => {
    const { app } = await mount("", { routes: board });
    await click(q(app, '[data-new-session="open"]'));
    const panel = q(app, ".ns-panel");
    await click(q(panel, '[data-repo="kuhyx/todoImplementer"]'));
    await click(q(panel, "[data-new-session=scope], .nt-picked"));
    await click(q(panel, '[data-repo="kuhyx/utils"]'));
    expect(q(panel, '[data-new-session="create"]').title).toBe("pick one repo: a session runs in one checkout");
  });

  it("shows a loader naming GET /api/board while the repos take a second, and closes on Escape", async () => {
    const { app } = await mount("", { routes: { "GET /api/board": () => new Promise(() => {}) } });
    await click(q(app, '[data-new-session="open"]'));
    await vi.advanceTimersByTimeAsync(1000);
    const panel = q(app, ".ns-panel");
    expect(q(panel, ".loader").textContent).toContain("GET /api/board");
    panel.dispatchEvent(new KeyboardEvent("keydown", { bubbles: true, key: "Escape" }));
    expect(panel.hidden).toBe(true);
  });

  it("keeps the form and names the refusal", async () => {
    const harness = await mount("", { routes: { ...board, "POST /api/sessions/new": () => result({ ok: false, refused: true, summary: "3 phone turns already running" }) } });
    await click(q(harness.app, '[data-new-session="open"]'));
    const panel = q(harness.app, ".ns-panel");
    await click(q(panel, '[data-repo="kuhyx/utils"]'));
    await type(q(panel, "textarea"), "hi");
    await click(q(panel, '[data-new-session="create"]'));
    expect(panel.hidden).toBe(false);
    expect(q(panel, ".outcome").title).toBe("3 phone turns already running");
    expect(q<HTMLTextAreaElement>(panel, "textarea").value).toBe("hi");
  });
});

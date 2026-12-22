/** The board's top bar (part 89abc8ca-2): the + sits in it, and search, repo and sort hide behind Advanced. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { defineApp, TiApp } from "@/components/app";
import { makeUsage } from "@/test/fixture-detail";
import { makeBoard, NOW } from "@/test/fixtures";
import { installEventSource, settle, stubFetch } from "@/test/net";

const q = <T extends Element = HTMLElement>(sel: string): T => {
  const element = document.querySelector<T>(sel);
  if (element === null) throw new Error(`no ${sel}`);
  return element;
};

async function mountApp(hash = ""): Promise<TiApp> {
  history.replaceState(null, "", `/${hash}`);
  stubFetch({ "GET /api/board": () => makeBoard(), "GET /api/usage": () => makeUsage() });
  const app = new TiApp();
  document.body.append(app);
  await settle(0);
  return app;
}

beforeEach(() => {
  vi.useFakeTimers();
  installEventSource();
  document.head.innerHTML = '<meta name="todoimpl-build" content="abc1234"><meta name="todoimpl-build-name" content="Radom"><meta name="todoimpl-csrf" content="tok">';
  document.body.replaceChildren();
  defineApp();
});

afterEach(() => {
  document.body.replaceChildren();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("board top bar", () => {
  it("puts the + in the top bar and hides search, repo and sort until Advanced opens them", async () => {
    await mountApp();
    expect(q(".usage-host ti-new-task [data-new-task=open]")).not.toBeNull();
    const advanced = q<HTMLButtonElement>(".usage-host [data-advanced]");
    expect(advanced.textContent).toBe("");
    expect(advanced.getAttribute("aria-label")).not.toBe("");
    expect(q(".toolbar").hidden).toBe(true);
    expect(advanced.getAttribute("aria-expanded")).toBe("false");
    advanced.click();
    expect(q(".toolbar").hidden).toBe(false);
    expect(advanced.getAttribute("aria-expanded")).toBe("true");
    await settle(3000);
    expect(q(".toolbar").hidden).toBe(false);
    advanced.click();
    expect(q(".toolbar").hidden).toBe(true);
  });

  it("opens Advanced by itself when the link already filters, so a filter is never invisible", async () => {
    await mountApp("#q=fix");
    expect(q(".toolbar").hidden).toBe(false);
    expect(q(".usage-host [data-advanced]").getAttribute("aria-expanded")).toBe("true");
  });

  it("names the build after its city, not its hash", async () => {
    await mountApp();
    expect(q(".usage-host .build").textContent).toBe("Radom");
  });

  it("starts a new Claude Code session from the top bar and opens its card once the board lists it", async () => {
    history.replaceState(null, "", "/");
    const id = "31111111-2222-4333-8444-555555555555";
    const card = {
      attach_command: null, column: "running", current: "", cwd: "/home/kuhy/src/x", id, kind: "working", model: "claude-opus-5-5", open_reason: null,
      project: "x", resume_command: `claude --resume ${id}`, send_reason: null, terminal: null, title: "reply pong", updated: NOW,
    };
    let listed = false;
    const posts: unknown[] = [];
    // The picker shows the board's models (the server's newest of each family), not the page's built-in list.
    const models = [{ id: "claude-opus-5-7", label: "Opus 5.7" }, { id: "claude-sonnet-5-7", label: "Sonnet 5.7", note: "default" as const }];
    const picker = { choices: models, enabled: true, id: "model" as const, label: "Model", reason: null, value: "claude-sonnet-5-7" };
    const base = makeBoard();
    const board = { ...base, tasks: base.tasks.map((task, index) => (index === 0 ? { ...task, actions: [...task.actions, picker] } : task)) };
    const [repo] = board.repos;
    stubFetch({
      "GET /api/board": () => (listed ? { ...board, sessions: [card] } : board),
      "GET /api/usage": () => makeUsage(),
      "POST /api/sessions/new": (init: RequestInit | undefined) => {
        posts.push(JSON.parse(String(init?.body)));
        return { argv: [], ok: true, refused: false, session: id, stderr: "", stdout: "", summary: "started" };
      },
    });
    document.body.append(new TiApp());
    await settle(0);
    const opener = q<HTMLButtonElement>(".usage-host [data-new-session=open]");
    expect(opener.getAttribute("aria-label")).not.toBe(q(".usage-host [data-new-task=open]").getAttribute("aria-label"));
    opener.click();
    await settle(0);
    const panel = q(".usage-host .ns-panel");
    expect(panel.hidden).toBe(false);
    expect([...panel.querySelectorAll<HTMLElement>("[data-model]")].map((b) => b.dataset.model)).toEqual(["claude-opus-5-7", "claude-sonnet-5-7"]);
    q<HTMLButtonElement>(`.ns-panel [data-repo="${repo ?? ""}"]`).click();
    const box = q<HTMLTextAreaElement>(".ns-panel textarea");
    box.value = "reply pong";
    box.dispatchEvent(new Event("input", { bubbles: true }));
    q<HTMLButtonElement>("[data-new-session=create]").click();
    await settle(0);
    expect(posts).toEqual([{ model: "claude-sonnet-5-7", repo, text: "reply pong" }]);
    expect(panel.hidden).toBe(true);
    expect(q("ti-session").hidden).toBe(true);
    listed = true;
    await settle(3000);
    expect(q("ti-session").hidden).toBe(false);
  });
});

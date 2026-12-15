import { afterEach, describe, expect, it, vi } from "vitest";

import { renderBoard } from "@/components/board-columns";
import { defineSession, TiSession } from "@/components/session-drawer";
import { buildView } from "@/lib/board-model";
import { DEFAULT_STATE } from "@/lib/hash-state";
import { board as boardSchema, type SessionCard } from "@/lib/schemas";
import { makeBoard, NOW } from "@/test/fixtures";

const ID = "11111111-2222-4333-8444-555555555555";

function session(over: Partial<SessionCard> = {}): SessionCard {
  return {
    attach_command: null,
    column: "needs_you",
    current: "All pushed.",
    cwd: "/home/kuhy/src/x",
    id: ID,
    kind: "finished",
    model: null,
    open_reason: "it runs in Terminator on the PC",
    project: "x",
    resume_command: `cd /home/kuhy/src/x && claude --resume ${ID}`,
    send_reason: "it runs in Terminator on the PC: type there",
    terminal: "Terminator",
    title: "fix the thing",
    updated: NOW - 60,
    ...over,
  };
}

afterEach(() => {
  document.body.replaceChildren();
  vi.unstubAllGlobals();
});

describe("session cards on the board", () => {
  it("the board contract takes them, and each sits in its column above the cards", () => {
    const done = session({ column: "done", id: "31111111-2222-4333-8444-555555555555", kind: "done" });
    const board = boardSchema.parse({ ...makeBoard(), sessions: [session(), session({ column: "running", id: "21111111-2222-4333-8444-555555555555", kind: "working" }), done] });
    const view = buildView(board, DEFAULT_STATE);
    expect(view.find((c) => c.id === "needs_you")?.sessions.map((s) => s.kind)).toEqual(["finished"]);
    expect(view.find((c) => c.id === "running")?.sessions.map((s) => s.kind)).toEqual(["working"]);
    expect(view.find((c) => c.id === "done")?.sessions.map((s) => s.kind)).toEqual(["done"]);
    const onSession = vi.fn();
    const root = renderBoard(view, DEFAULT_STATE, NOW, { onColumn: vi.fn(), onOpen: vi.fn(), onSession });
    const card = root.querySelector<HTMLButtonElement>(`[data-session="${ID}"]`);
    expect(card?.textContent).toContain("Terminator");
    expect(card?.textContent).toContain("Says done");
    card?.click();
    expect(onSession).toHaveBeenCalledWith(ID);
  });

  it("a repo filter hides them (they have no note)", () => {
    const board = boardSchema.parse({ ...makeBoard(), sessions: [session()] });
    const view = buildView(board, { ...DEFAULT_STATE, repo: "kuhyx/x" });
    expect(view.every((c) => c.sessions.length === 0)).toBe(true);
  });
});

describe("<ti-session>", () => {
  it("greys out Send and Open with the server's reasons for a session in his own terminal", () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => undefined)));
    defineSession();
    const drawer = new TiSession();
    document.body.append(drawer);
    drawer.show(session());
    const send = [...drawer.querySelectorAll("button")].find((b) => b.textContent === "Send");
    expect(send?.disabled).toBe(true);
    expect(send?.title).toBe("it runs in Terminator on the PC: type there");
    const open = drawer.querySelector<HTMLButtonElement>('[aria-label="Open in terminal"]');
    expect(open?.disabled).toBe(true);
    const box = drawer.querySelector("textarea");
    box?.focus();
    drawer.show(session({ send_reason: null }));  // a board poll: same session, new reasons
    expect(drawer.querySelector("textarea")).toBe(box);
    expect([...drawer.querySelectorAll("button")].find((b) => b.textContent === "Send")?.disabled).toBe(false);
  });
  it("moves a session to the board and deletes it only on a second click, as the old /sessions page did", async () => {
    document.head.innerHTML = '<meta name="todoimpl-csrf" content="tok123">';
    const ok = { argv: [], ok: true, refused: false, session: null, stderr: "", stdout: "", summary: "done" };
    const fetchMock = vi.fn(() => Promise.resolve(Response.json(ok)));
    vi.stubGlobal("fetch", fetchMock);
    defineSession();
    const drawer = new TiSession();
    const onClose = vi.fn();
    drawer.onClose = onClose;
    document.body.append(drawer);
    drawer.show(session());
    drawer.querySelector<HTMLButtonElement>('[aria-label="Move to board"]')?.click();
    await vi.waitFor(() => { expect(onClose).toHaveBeenCalledTimes(1); });
    const urls = (): string[] => fetchMock.mock.calls.map((call: unknown[]) => String(call[0]));
    expect(urls().filter((u) => u.includes("/api/sessions/handoff"))).toHaveLength(1);
    drawer.show(session());
    const trash = drawer.querySelector<HTMLButtonElement>('[aria-label="move to the trash"]');
    expect(trash).not.toBeNull();
    trash?.click();
    expect(urls().some((u) => u.includes("/api/sessions/delete"))).toBe(false);  // armed, not sent
    trash?.click();
    await vi.waitFor(() => { expect(urls().some((u) => u.includes("/api/sessions/delete"))).toBe(true); });
  });
});

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { entry, sid, tool, transcriptPage } from "#fixtures/fixture-sessions";
import { stubFetch } from "#fixtures/net";
import { flush } from "#fixtures/sessions-harness";
import { transcriptUrl } from "@/sessions/api";
import { Transcript, TRANSCRIPT_POLL_MS, TRANSCRIPT_RETRY_MS } from "@/sessions/transcript";

const ID = sid(1);
const URL_ = `/api/sessions/${ID}/transcript`;

beforeEach(() => { vi.useFakeTimers(); });
afterEach(() => {
  document.body.replaceChildren();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function mountTranscript(pages: (url: string) => unknown, onIdle = vi.fn()): { onIdle: typeof onIdle; stub: ReturnType<typeof stubFetch>; view: Transcript } {
  const stub = stubFetch({ [`GET ${URL_}`]: (_init: unknown, url: string) => pages(url) });
  const view = new Transcript(ID, { onIdle });
  document.body.append(view.element);
  return { onIdle, stub, view };
}

const q = (view: Transcript, selector: string): HTMLElement => view.element.querySelector<HTMLElement>(selector)!;
const qa = (view: Transcript, selector: string): HTMLElement[] => [...view.element.querySelectorAll<HTMLElement>(selector)];
const urls = (stub: ReturnType<typeof stubFetch>): string[] => stub.calls.map((call) => call.url);

describe("the transcript", () => {
  it("is hidden and reads nothing until opened, then shows prompts and replies in full, newest last", async () => {
    const long = "x".repeat(9000);
    const { stub, view } = mountTranscript(() => transcriptPage(1, { entries: [entry({ text: long }), entry({ kind: "reply", text: "pong, **red**" })] }));
    expect(view.element.hidden).toBe(true);
    expect(stub.calls).toHaveLength(0);
    view.open();
    await flush();
    expect(view.element.hidden).toBe(false);
    expect(urls(stub)).toEqual([URL_]);
    expect(qa(view, ".tx-list > li").map((row) => row.dataset.kind)).toEqual(["prompt", "reply"]);
    expect(q(view, ".tx-prompt .tx-text").textContent).toBe(long);
    expect(q(view, ".tx-reply").textContent).toContain("pong");
  });

  it("shows a tool call as one line that expands to its input in full and its output, with a cut glyph when cut", async () => {
    const input = `{"command": "${"y".repeat(5000)}"}`;
    const { view } = mountTranscript(() => transcriptPage(1, { entries: [tool("t1", { cut: true, input, output: "o".repeat(4000) })] }));
    view.open();
    await flush();
    const head = q(view, ".tx-tool-head");
    expect(head.getAttribute("aria-expanded")).toBe("false");
    expect(head.textContent).toBe("Bashls t1");
    expect(view.element.querySelector(".tx-input")).toBeNull();
    expect(q(view, ".tx-tool-head .tx-cut").title).toBe("cut at 4,000 characters");
    head.click();
    expect(q(view, ".tx-tool-head").getAttribute("aria-expanded")).toBe("true");
    expect(q(view, ".tx-input").textContent).toBe(input);
    expect(q(view, ".tx-output").textContent).toHaveLength(4000);
    expect(q(view, ".tx-tool-body .tx-cut")).not.toBeNull();
    q(view, ".tx-tool-head").click();
    expect(view.element.querySelector(".tx-input")).toBeNull();
  });

  it("expands a sub-agent call to its prompt and its final result only", async () => {
    const agent = tool("a1", { agent: true, input: "find the bug", name: "Agent", output: "it is in x.py", text: "find the bug" });
    const { view } = mountTranscript(() => transcriptPage(1, { entries: [agent] }));
    view.open();
    await flush();
    expect(q(view, ".tx-tool").dataset.agent).toBe("true");
    q(view, ".tx-tool-head").click();
    expect(qa(view, ".tx-tool-body pre").map((pre) => pre.textContent)).toEqual(["find the bug", "it is in x.py"]);
    expect(q(view, ".tx-input").title).toBe("your prompt");
  });

  it("marks a tool that answered an error", async () => {
    const { view } = mountTranscript(() => transcriptPage(1, { entries: [tool("t1", { error: true })] }));
    view.open();
    await flush();
    expect(q(view, ".tx-tool").dataset.error).toBe("true");
    expect(q(view, ".tx-error").title).toBe("the tool answered an error");
  });

  it("long-polls ?after=end while running, appends, fills a late result into its tool row, and stops when the turn ends", async () => {
    const pages = [
      transcriptPage(1, { end: 900, entries: [entry({ text: "go" }), tool("t9", { output: null })], running: true }),
      transcriptPage(1, { end: 1200, entries: [entry({ id: "t9", kind: "result", output: "done 9", text: "" }), entry({ kind: "reply", text: "pong" })], running: true, start: 900 }),
      transcriptPage(1, { end: 1300, entries: [], running: false, start: 1200 }),
    ];
    let index = 0;
    const { onIdle, stub, view } = mountTranscript(() => pages[Math.min(index++, pages.length - 1)]);
    view.open();
    await flush();
    expect(q(view, ".tx-status .loader").textContent).toContain("Watching");
    await vi.advanceTimersByTimeAsync(TRANSCRIPT_POLL_MS);
    await flush();
    expect(urls(stub)).toEqual([URL_, `${URL_}?after=900&wait=1`]);
    expect(qa(view, ".tx-list > li").map((row) => row.dataset.kind)).toEqual(["prompt", "tool", "reply"]);
    q(view, ".tx-tool-head").click();
    expect(q(view, ".tx-output").textContent).toBe("done 9");
    await vi.advanceTimersByTimeAsync(TRANSCRIPT_POLL_MS);
    await flush();
    expect(urls(stub).at(-1)).toBe(`${URL_}?after=1200&wait=1`);
    expect(onIdle).toHaveBeenCalledOnce();
    expect(view.element.querySelector(".tx-status .loader")).toBeNull();
    await vi.advanceTimersByTimeAsync(TRANSCRIPT_POLL_MS * 3);
    expect(stub.calls).toHaveLength(3);
  });

  it("stops asking for new lines when closed, and goes on from where it was when reopened", async () => {
    const { stub, view } = mountTranscript(() => transcriptPage(1, { running: true }));
    view.open();
    await flush();
    view.close();
    expect(view.element.hidden).toBe(true);
    await vi.advanceTimersByTimeAsync(TRANSCRIPT_POLL_MS * 3);
    expect(stub.calls).toHaveLength(1);
    view.open();
    await vi.advanceTimersByTimeAsync(TRANSCRIPT_POLL_MS);
    await flush();
    expect(urls(stub)).toEqual([URL_, `${URL_}?after=900&wait=1`]);
  });

  it("after a failed long poll, waits TRANSCRIPT_RETRY_MS before asking again, not TRANSCRIPT_POLL_MS", async () => {
    let isFail = false;
    const { stub, view } = mountTranscript(() => (isFail ? new Error("down") : transcriptPage(1, { running: true })));
    view.open();
    await flush();
    isFail = true;
    await vi.advanceTimersByTimeAsync(TRANSCRIPT_POLL_MS);
    await flush();
    expect(stub.calls).toHaveLength(2);
    await vi.advanceTimersByTimeAsync(TRANSCRIPT_RETRY_MS - TRANSCRIPT_POLL_MS);
    expect(stub.calls).toHaveLength(2);
    isFail = false;
    await vi.advanceTimersByTimeAsync(TRANSCRIPT_POLL_MS);
    await flush();
    expect(urls(stub)).toEqual([URL_, `${URL_}?after=900&wait=1`, `${URL_}?after=900&wait=1`]);
  });

  it("follows a turn a send just started (kick), though the last read said it was idle", async () => {
    const { stub, view } = mountTranscript(() => transcriptPage(1));
    view.kick();
    await flush();
    expect(view.isOpen).toBe(true);
    await vi.advanceTimersByTimeAsync(TRANSCRIPT_POLL_MS);
    expect(stub.calls).toHaveLength(1);
    view.kick();
    await vi.advanceTimersByTimeAsync(TRANSCRIPT_POLL_MS);
    await flush();
    expect(urls(stub)).toEqual([URL_, `${URL_}?after=900&wait=1`]);
  });

  it("loads the page before `start` on scrolling up (or its button) and puts it above", async () => {
    const { stub, view } = mountTranscript((url) => {
      return url.includes("before=")
        ? transcriptPage(1, { entries: [entry({ text: "older" })], more: false, start: 0 })
        : transcriptPage(1, { more: true });
    });
    view.open();
    await flush();
    const scroll = q(view, ".tx-scroll");
    scroll.scrollTop = 0;
    scroll.dispatchEvent(new Event("scroll"));
    await flush();
    expect(urls(stub)).toEqual([URL_, `${URL_}?before=400`]);
    expect(q(view, ".tx-list > li .tx-text").textContent).toBe("older");
    expect(view.element.querySelector("[data-older]")).toBeNull();
  });

  it("offers the older page as a button while there is one", async () => {
    const { stub, view } = mountTranscript(() => transcriptPage(1, { more: true }));
    view.open();
    await flush();
    q(view, "[data-older]").click();
    await flush();
    expect(urls(stub).at(-1)).toBe(transcriptUrl(ID, { before: 400 }));
  });

  it("shows a loader naming the request after 1 s, and the server's error with a retry", async () => {
    let isFail = true;
    const { view } = mountTranscript(() => (isFail ? new Error("down") : transcriptPage(1)));
    const never = mountTranscript(() => new Promise(() => {}));
    never.view.open();
    await vi.advanceTimersByTimeAsync(1000);
    expect(q(never.view, ".loader").textContent).toContain(`GET ${URL_}`);
    vi.unstubAllGlobals();
    stubFetch({ [`GET ${URL_}`]: () => (isFail ? new Error("down") : transcriptPage(1)) });
    view.open();
    await flush();
    expect(q(view, ".failure").title).toContain("cannot reach the server");
    isFail = false;
    q(view, ".failure button").click();
    await flush();
    expect(qa(view, ".tx-list > li")).toHaveLength(3);
  });
});

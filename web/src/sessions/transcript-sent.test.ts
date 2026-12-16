import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { entry, sid, transcriptPage } from "#fixtures/fixture-sessions";
import { stubFetch } from "#fixtures/net";
import { flush } from "#fixtures/sessions-harness";
import { Transcript, TRANSCRIPT_POLL_MS } from "@/sessions/transcript";

// kuhy, 2026-12-16: "it usually does NOT show what I send if claude is in the middle of thinking or executing
// something". A message sent mid-turn shows as sent until the prompt that took it in is read.
const ID = sid(1);
const URL_ = `/api/sessions/${ID}/transcript`;

beforeEach(() => { vi.useFakeTimers(); });
afterEach(() => {
  document.body.replaceChildren();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function mount(pages: (url: string) => unknown): Transcript {
  stubFetch({ [`GET ${URL_}`]: (_init: unknown, url: string) => pages(url) });
  const view = new Transcript(ID);
  document.body.append(view.element);
  return view;
}

const rows = (view: Transcript): (string | undefined)[][] => [...view.element.querySelectorAll<HTMLElement>(".tx-list > li")].map((row) => [row.dataset.kind, row.querySelector(".tx-text")?.textContent ?? undefined]);

describe("a message just sent", () => {
  it("shows as sent at the bottom, with its wait named, until a read prompt holds it", async () => {
    let taken = false;
    const view = mount((url) => {
      if (!url.includes("after=")) return transcriptPage(1, { entries: [entry({ text: "build it" })], running: true });
      return transcriptPage(1, { end: 1200, entries: taken ? [entry({ text: '<pasted_content id="bba9">\nalso make   a mobile app\n/tmp/a.png' })] : [entry({ kind: "reply", text: "working" })], running: true, start: 900 });
    });
    view.open();
    await flush();
    view.kick("  also make\na mobile app ");
    expect(rows(view)).toEqual([["prompt", "build it"], ["sent", "also make a mobile app"]]);
    expect(view.element.querySelector(".tx-sent")?.textContent).toContain("Sent: Claude takes it in at its next step");
    await vi.advanceTimersByTimeAsync(TRANSCRIPT_POLL_MS);
    await flush();
    expect(rows(view).at(-1)).toEqual(["sent", "also make a mobile app"]);
    taken = true;
    await vi.advanceTimersByTimeAsync(TRANSCRIPT_POLL_MS);
    await flush();
    expect(view.sent).toEqual([]);
    expect(rows(view).map(([kind]) => kind)).not.toContain("sent");
  });

  it("is not taken off by an older page or by an empty send, and one prompt takes one copy", async () => {
    const view = mount((url) => {
      if (url.includes("before=")) return transcriptPage(1, { entries: [entry({ text: "again" })], more: false, start: 0 });
      if (url.includes("after=")) return transcriptPage(1, { end: 1200, entries: [entry({ text: "again" })], running: false, start: 900 });
      return transcriptPage(1, { more: true });
    });
    view.open();
    await flush();
    view.kick("");
    view.kick("again");
    view.kick("again");
    expect(view.sent).toEqual(["again", "again"]);
    view.element.querySelector<HTMLButtonElement>("[data-older]")?.click();
    await flush();
    expect(view.sent).toEqual(["again", "again"]);
    await vi.advanceTimersByTimeAsync(TRANSCRIPT_POLL_MS);
    await flush();
    expect(view.sent).toEqual(["again"]);
  });
});

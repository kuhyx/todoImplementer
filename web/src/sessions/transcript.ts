/**
 * One session's transcript, opened from its expanded row: prompts and replies in full, each tool call as a one-line
 * row that expands on click to its input in full and its output (a "cut" glyph when the server cut it at 4,000
 * characters), a sub-agent call as one row that expands to its prompt and final result. Newest at the bottom;
 * scrolling up (or the button at the top) loads the page before `start`. While the server says `running`, it reads
 * `?after=end&wait=1` (the server answers once the transcript grows, at most 20 s on) and asks again
 * at once, so a new line shows as soon as Claude writes it; it stops when the turn ends or the transcript is closed. A late `result` entry fills the
 * tool row with the same id. A message just sent shows at the bottom as sent until the prompt holding it is read: Claude
 * Code takes a message typed mid-turn in only at its next step (kuhy, 2026-12-16: "it usually does NOT show what I send").
 */
import type { Page } from "@/sessions/api";
import type { TranscriptEntry, Transcript as TranscriptPage } from "@/sessions/schemas";

import { loader, SLOW_MS } from "@/components/feedback";
import { icon, iconButton } from "@/components/icons";
import { h } from "@/lib/dom";
import { errorText } from "@/lib/http";
import { renderMarkdown } from "@/lib/markdown";
import { loadTranscript, transcriptUrl } from "@/sessions/api";
import { talk } from "@/sessions/labels";

export const TRANSCRIPT_POLL_MS = 100; // the gap between two long-poll reads (kuhy: "just watch it")
/** After a failed read, the next one waits this long, so a down server is not asked ten times a second. */
export const TRANSCRIPT_RETRY_MS = 3000;
/** Scrolled this close to the top, the older page loads. */
const NEAR_TOP_PX = 48;
const NEAR_BOTTOM_PX = 48;
/** A sent message is matched to the prompt that took it in by this much of its start (the paste may add image paths). */
const SENT_MATCH_CHARS = 200;

function squash(text: string): string {
  return text.replaceAll(/\s+/gu, " ").trim();
}

type Load = "first" | "older" | "poll";
type Fetch = (id: string, page: Page) => Promise<TranscriptPage>;

export interface TranscriptHooks {
  /** The turn the poll followed has ended: the list's row changed too. */
  onIdle?: () => void;
}

function glyph(name: Parameters<typeof icon>[0], text: string, cls: string): HTMLElement {
  const mark = h("span", { attrs: { "aria-label": text, role: "img", title: text }, class: cls });
  mark.append(icon(name));
  return mark;
}

export class Transcript {
  readonly #id: string;
  readonly #fetch: Fetch;
  readonly #hooks: TranscriptHooks;
  readonly #list = h("ol", { class: "tx-list" });
  readonly #status = h("div", { class: "tx-status" });
  readonly #top = h("div", { class: "tx-top" });
  readonly #scroll: HTMLElement;
  #entries: TranscriptEntry[] = [];
  #sent: string[] = [];
  readonly #expanded = new WeakSet<TranscriptEntry>();
  #start = 0;
  #end = 0;
  #more = false;
  #running = false;
  #isLoaded = false;
  #isOpen = false;
  #loading: Load | null = null;
  #slow = false;
  #error: null | string = null;
  #timer: ReturnType<typeof setTimeout> | undefined;
  readonly element: HTMLElement;

  constructor(id: string, hooks: TranscriptHooks = {}, fetch: Fetch = loadTranscript) {
    this.#id = id;
    this.#hooks = hooks;
    this.#fetch = fetch;
    this.#scroll = h("div", { attrs: { "aria-label": talk.transcript, role: "log", tabindex: 0 }, class: "tx-scroll", on: { scroll: () => { this.#onScroll(); } } }, this.#top, this.#list, this.#status);
    this.element = h("section", { attrs: { "aria-label": talk.transcript, "data-transcript": id, hidden: true }, class: "transcript" }, this.#scroll);
  }

  get isOpen(): boolean {
    return this.#isOpen;
  }

  get isRunning(): boolean {
    return this.#running;
  }

  /** Before a redraw moves it in the page (which resets its scroll): answers how to put the scroll back. */
  keepScroll(): () => void {
    const top = this.#scroll.scrollTop;
    return () => { this.#scroll.scrollTop = top; };
  }

  /** Shows it and reads the newest page (once; a reopen polls on from where it was). */
  open(): void {
    if (this.#isOpen) return;
    this.#isOpen = true;
    this.element.hidden = false;
    if (this.#isLoaded) {
      this.#paint();
      if (this.#running) this.#schedule();
      return;
    }
    void this.#load("first");
  }

  /** Hides it and stops asking for new lines. */
  close(): void {
    this.#isOpen = false;
    this.element.hidden = true;
    clearTimeout(this.#timer);
    this.#timer = undefined;
  }

  /** The messages sent from here that no prompt read since holds yet. */
  get sent(): readonly string[] {
    return this.#sent;
  }

  /** A send or new session just started a turn: open (if closed) and follow it; `text` shows as sent until it is read. */
  kick(text = ""): void {
    this.#running = true;
    if (squash(text) !== "") this.#sent = [...this.#sent, squash(text)];
    if (!this.#isOpen) {
      this.open();
      return;
    }
    if (this.#loading === null) this.#schedule();
    this.#paint();
  }

  #schedule(): void {
    clearTimeout(this.#timer);
    const gap = this.#error === null ? TRANSCRIPT_POLL_MS : TRANSCRIPT_RETRY_MS;
    this.#timer = setTimeout(() => { this.#timer = undefined; void this.#load("poll"); }, gap);
  }

  #page(kind: Load): Page {
    if (kind === "older") return { before: this.#start };
    return kind === "poll" && this.#isLoaded ? { after: this.#end } : null;
  }

  async #load(kind: Load): Promise<void> {
    if (this.#loading !== null || !this.#isOpen) return;
    this.#loading = kind;
    this.#error = null;
    const slow = setTimeout(() => { this.#slow = true; this.#paint(); }, SLOW_MS);
    const wasRunning = this.#running;
    const isAtBottom = this.#isAtBottom();
    const height = this.#scroll.scrollHeight;
    try {
      this.#take(kind, await this.#fetch(this.#id, this.#page(kind)));
    } catch (error) {
      this.#error = errorText(error);
    }
    clearTimeout(slow);
    this.#slow = false;
    this.#loading = null;
    if (!this.#isOpen) return;
    this.#paint();
    if (kind === "older") this.#scroll.scrollTop += this.#scroll.scrollHeight - height;
    else if (kind === "first" || isAtBottom) this.#scroll.scrollTop = this.#scroll.scrollHeight;
    if (this.#running) this.#schedule();
    else if (wasRunning && this.#error === null) this.#hooks.onIdle?.();
  }

  #take(kind: Load, page: TranscriptPage): void {
    this.#running = page.running;
    if (kind !== "older") this.#arrived(page.entries);
    if (kind === "older") {
      this.#entries = [...this.#merge([], page.entries), ...this.#entries];
      this.#start = page.start;
      this.#more = page.more;
      return;
    }
    if (kind === "first" || !this.#isLoaded) {
      this.#entries = this.#merge([], page.entries);
      this.#start = page.start;
      this.#more = page.more;
      this.#isLoaded = true;
    } else this.#entries = this.#merge(this.#entries, page.entries);
    this.#end = page.end;
  }

  /** Each newly read prompt takes the first sent message it holds off the sent list. */
  #arrived(fresh: readonly TranscriptEntry[]): void {
    for (const entry of fresh) {
      if (entry.kind !== "prompt") continue;
      const text = squash(entry.text);
      const index = this.#sent.findIndex((sent) => text.includes(sent.slice(0, SENT_MATCH_CHARS)));
      if (index >= 0) this.#sent = this.#sent.toSpliced(index, 1);
    }
  }

  /** Appends `fresh` to `kept`; a `result` fills its tool row (in either) instead of making a row. */
  #merge(kept: TranscriptEntry[], fresh: readonly TranscriptEntry[]): TranscriptEntry[] {
    const rows = [...kept];
    for (const entry of fresh) {
      if (entry.kind !== "result") {
        rows.push(entry);
        continue;
      }
      const tool = rows.findLast((row) => row.kind === "tool" && row.id !== null && row.id === entry.id);
      if (tool === undefined) continue;
      tool.output = entry.output;
      tool.cut = entry.cut;
      tool.error = entry.error;
    }
    return rows;
  }

  #isAtBottom(): boolean {
    return this.#scroll.scrollHeight - this.#scroll.scrollTop - this.#scroll.clientHeight <= NEAR_BOTTOM_PX;
  }

  #onScroll(): void {
    if (this.#more && this.#isLoaded && this.#scroll.scrollTop <= NEAR_TOP_PX) void this.#load("older");
  }

  #toggle(entry: TranscriptEntry): void {
    if (this.#expanded.has(entry)) this.#expanded.delete(entry);
    else this.#expanded.add(entry);
    this.#paint();
  }

  #row(entry: TranscriptEntry): HTMLElement {
    if (entry.kind === "prompt") {
      return h("li", { attrs: { "data-kind": "prompt" }, class: "tx-prompt" }, glyph("person", talk.prompt, "tx-who"), h("p", { class: "tx-text", text: entry.text }));
    }
    if (entry.kind === "thinking") return h("li", { attrs: { "data-kind": "thinking" }, class: "tx-thinking" }, h("p", { class: "tx-text", text: entry.text }));
    return entry.kind === "reply" ? h("li", { attrs: { "data-kind": "reply" }, class: "tx-reply" }, glyph("robot", talk.reply, "tx-who"), renderMarkdown(entry.text)) : this.#tool(entry);
  }

  #tool(entry: TranscriptEntry): HTMLElement {
    const isOpen = this.#expanded.has(entry);
    const name = entry.name ?? "";
    const head = h(
      "button",
      { attrs: { "aria-expanded": isOpen, title: entry.agent ? talk.agent : name, type: "button" }, class: "tx-tool-head", on: { click: () => { this.#toggle(entry); } } },
      icon(entry.agent ? "robot" : "built"),
      h("strong", { class: "tx-tool-name", text: name }),
      h("span", { class: "tx-tool-line", text: entry.text }),
      entry.error && glyph("failed", talk.toolError, "tx-error"),
      entry.cut && glyph("cut", talk.cut, "tx-cut"),
    );
    const body = isOpen && h(
      "div",
      { class: "tx-tool-body" },
      entry.input !== null && h("pre", { attrs: { "aria-label": entry.agent ? talk.prompt : talk.input, title: entry.agent ? talk.prompt : talk.input }, class: "tx-input", text: entry.input }),
      entry.output !== null && h("pre", { attrs: { "aria-label": talk.output, title: talk.output }, class: "tx-output", text: entry.output }),
      entry.output !== null && entry.cut && glyph("cut", talk.cut, "tx-cut"),
    );
    return h("li", { attrs: { "data-agent": String(entry.agent), "data-error": String(entry.error), "data-kind": "tool", "data-tool": entry.id ?? "" }, class: "tx-tool" }, head, body);
  }

  #paint(): void {
    const isOlder = this.#loading === "older" && this.#slow;
    this.#top.replaceChildren(
      ...(isOlder ? [loader(`${talk.readingTranscript} (GET ${transcriptUrl(this.#id, { before: this.#start })})`)] : []),
      ...(this.#more && !isOlder ? [iconButton("chevron", talk.older, { "data-older": true }, () => { void this.#load("older"); }, "tx-older")] : []),
    );
    this.#list.replaceChildren(
      ...this.#entries.map((entry) => this.#row(entry)),
      ...this.#sent.map((text) => h("li", { attrs: { "aria-label": talk.sentWaiting, "data-kind": "sent", title: talk.sentWaiting }, class: "tx-prompt tx-sent" }, glyph("person", talk.prompt, "tx-who"), h("p", { class: "tx-text", text }), loader(talk.sentWaiting))),
    );
    const isFirst = this.#loading === "first" && this.#slow;
    this.#status.replaceChildren(
      ...(isFirst ? [loader(`${talk.readingTranscript} (GET ${transcriptUrl(this.#id)})`)] : []),
      ...(this.#running && !isFirst ? [loader(talk.waitPoll)] : []),
      ...(this.#error === null ? [] : [h("p", { attrs: { "aria-label": this.#error, role: "alert", title: this.#error }, class: "failure" }, icon("failed"), iconButton("retry", "load again", {}, () => { void this.#load(this.#isLoaded ? "poll" : "first"); }))]),
    );
  }
}

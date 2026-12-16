/**
 * <ti-session>: one of kuhy's own sessions opened from the board (DOCS-term.md, His own sessions). The feed is
 * its transcript, as the terminal shows it; the compose box is always there. Send types into a session the
 * board hosts or resumes a quit one in the board's tmux; Open shows a board-hosted one in Terminator; Done
 * marks it done (and ends it when the board hosts it), not while Claude is working in it (kuhy, 2026-12-16). Every
 * refusal reason comes from the server. Same layout as a card's drawer (components/drawer-line.ts): the
 * transcript takes the screen; title, status, project and the actions share one line at the bottom, where it runs
 * and its model are in Details, and the message box under it grows from one line, the Send arrow at its right.
 */
import type { SessionCard } from "@/lib/schemas";

import { DetailsPanel, fitBox, messageBox, sendArrow } from "@/components/drawer-line";
import { iconButton } from "@/components/icons";
import { KIND_LABEL, whereLine } from "@/components/session-card";
import { csrfToken } from "@/lib/boot";
import { h } from "@/lib/dom";
import { errorText } from "@/lib/http";
import { type Action, postSessions } from "@/sessions/api";
import { deleteButton } from "@/sessions/parts";

/** Actions after which the session leaves the board (Done, Move to board, Delete): the drawer closes. */
const CLOSES: ReadonlySet<Action> = new Set<Action>(["delete", "end", "handoff"]);
import { Transcript } from "@/sessions/transcript";

function disabledWhy(button: HTMLButtonElement, reason: null | string): HTMLButtonElement {
  button.disabled = reason !== null;
  if (reason !== null) button.title = reason;
  return button;
}

export class TiSession extends HTMLElement {
  #session: null | SessionCard = null;
  #transcript: null | Transcript = null;
  readonly #box = messageBox(null);
  readonly #note = h("p", { attrs: { "aria-live": "polite", role: "status" }, class: "session-note" });
  #isBusy = false;
  onClose: () => void = () => undefined;
  onChanged: () => void = () => undefined;

  get sessionId(): null | string {
    return this.#session?.id ?? null;
  }

  /** Show `session`; the same id again only repaints the head and buttons (the board polled). */
  show(session: SessionCard): void {
    const isNew = this.#session?.id !== session.id;
    this.#session = session;
    if (isNew) {
      this.#transcript?.close();
      this.#transcript = new Transcript(session.id);
      this.#box.value = "";
      fitBox(this.#box);
      this.#note.textContent = "";
      this.#details.reset();
    }
    this.hidden = false;
    this.#paint();
    this.#transcript?.open();
  }

  hide(): void {
    this.#transcript?.close();
    this.#transcript = null;
    this.#session = null;
    this.hidden = true;
  }

  async #post(action: Action, body: Record<string, unknown>): Promise<void> {
    const csrf = csrfToken();
    if (csrf === null || this.#session === null || this.#isBusy) return;
    this.#isBusy = true;
    this.#note.textContent = "…";
    try {
      const result = await postSessions(action, { id: this.#session.id, ...body }, csrf);
      this.#note.textContent = result.summary;
      if (result.ok && action === "term") {
        this.#box.value = "";
        fitBox(this.#box);
        this.#transcript?.kick(typeof body.text === "string" ? body.text : "");
      }
      if (result.ok && CLOSES.has(action)) this.onClose();
      this.onChanged();
    } catch (error) {
      this.#note.textContent = errorText(error);
    } finally {
      this.#isBusy = false;
    }
  }

  #send(): void {
    const text = this.#box.value.trim();
    if (text !== "") void this.#post("term", { text });
  }

  #copy(text: string): void {
    void navigator.clipboard.writeText(text).then(
      () => {
        this.#note.textContent = "Copied.";
      },
      () => {
        this.#note.textContent = text;
      },
    );
  }

  readonly #details = new DetailsPanel();
  readonly #head = h("div", { class: "drawer-head" });
  readonly #buttons = h("span", { attrs: { "data-slot": "buttons" } });
  readonly #bar = h("div", { class: "drawer-bar" }, this.#head, this.#note, h("div", { class: "drawer-actions" }, this.#buttons));
  readonly #sendSlot = h("span", { class: "send-slot" });

  /** The skeleton, once per element: a board poll repaints only the head and the buttons, so typing keeps focus. */
  #build(): void {
    if (this.childElementCount > 0 || this.#transcript === null) return;
    this.#box.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) this.#send();
    });
    const onKey = (event: KeyboardEvent): void => {
      if (event.key === "Escape") this.onClose();
    };
    const aside = h(
      "aside",
      { attrs: { "aria-labelledby": "session-title", "aria-modal": "true", role: "dialog", tabindex: -1 }, class: "drawer session-drawer", on: { keydown: onKey } },
      h("div", { class: "drawer-scroll" }, h("div", { attrs: { "data-slot": "feed" } })),
      h("footer", { class: "drawer-send" }, this.#details.panel, this.#bar, h("div", { class: "send-line" }, this.#box, this.#sendSlot)),
    );
    this.replaceChildren(h("div", { class: "scrim", on: { click: () => { this.onClose(); } } }), aside);
  }

  #paint(): void {
    const session = this.#session;
    if (session === null || this.#transcript === null) return;
    this.#build();
    const feed = this.querySelector<HTMLElement>('[data-slot="feed"]');
    if (feed !== null && feed.firstElementChild !== this.#transcript.element) feed.replaceChildren(this.#transcript.element);
    const open = disabledWhy(iconButton("terminal", "Open in terminal", {}, () => void this.#post("open", {})), session.open_reason);
    const command = session.attach_command ?? session.resume_command;
    const copy = iconButton("copy", session.attach_command === null ? "Copy resume command" : "Copy attach command", {}, () => { this.#copy(command); });
    const done = h("button", { attrs: { type: "button" }, class: "btn", on: { click: () => void this.#post("end", {}) }, text: "Done" });
    // the server refuses Done while its claude is busy (sessions/termsession.done); a live one in kind working is
    if (session.kind === "working" && session.terminal !== null) disabledWhy(done, "Claude is still working: Done waits until it stops");
    // Move to board and Delete, as the old /sessions page had them; the server refuses a session it cannot move.
    const move = iconButton("robot", "Move to board", { "data-action": "handoff" }, () => void this.#post("handoff", {}));
    const remove = deleteButton(1, false, () => void this.#post("delete", {}));
    const close = iconButton("close", "Close", { "data-close": true }, () => { this.onClose(); });
    const where = [`Runs in: ${whereLine(session)}`, ...(session.model === null ? [] : [`Model: ${session.model}`]), `Folder: ${session.cwd}`];
    const toggle = this.#details.fill([h("p", { class: "card-meta", text: where.join(" · ") })]);
    this.#buttons.replaceChildren(...(toggle === null ? [] : [toggle]), open, copy, move, done, remove, close);
    this.#head.replaceChildren(
      h("h2", { attrs: { id: "session-title" }, class: "drawer-title", text: session.title }),
      h("p", { class: "card-meta", text: `${KIND_LABEL[session.kind]} · ${session.project}` }),
    );
    this.#sendSlot.replaceChildren(disabledWhy(sendArrow(() => { this.#send(); }), session.send_reason));
  }
}

export function defineSession(): void {
  if (customElements.get("ti-session") === undefined) customElements.define("ti-session", TiSession);
}

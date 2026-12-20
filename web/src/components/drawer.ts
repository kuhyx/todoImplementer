/**
 * <ti-drawer>: one board card over the whole browser, in a session drawer's format (components/session-drawer.ts;
 * kuhy, 2026-12-14: "I want ALL of the tasks to ALWAYS use the same format"). The transcript of the card's session
 * (the note's text until it has one) takes the screen; one line at the bottom holds the title, status and repo, the
 * Details toggle (repo parts), the model, effort and priority pickers and the icon actions; under it
 * the growing message box and the Send arrow (components/drawer-line.ts). Done when shows above the line while Start
 * lacks a done line. Every button is a server action; a disabled one carries its reason, and clicking it shows it.
 */
import type { Action, ActionId } from "@/lib/schemas-common";

import { STATUS_LABEL } from "@/components/card";
import { copyText } from "@/components/drawer-answers";
import { doneField, focusDone } from "@/components/drawer-done";
import { DetailsPanel, fitBox, messageBox, sendArrow } from "@/components/drawer-line";
import { PartsPanel } from "@/components/drawer-parts";
import { modelLabel, picker, trapTab, trashButton, withReason } from "@/components/drawer-shell";
import { loader, showToast } from "@/components/feedback";
import { iconButton } from "@/components/icons";
import { isStartConfirmed } from "@/components/start-confirm";
import { csrfToken } from "@/lib/boot";
import { h } from "@/lib/dom";
import { errorText, getJson, postAction } from "@/lib/http";
import { renderMarkdown } from "@/lib/markdown";
import { poll } from "@/lib/poller";
import { routes } from "@/lib/routes";
import { type TaskDetail, taskDetail } from "@/lib/schemas";
import { Transcript } from "@/sessions/transcript";

const DETAIL_POLL_MS = 5000;
/** An armed Done or Delete forgets its first click after this. */
const ARMED_MS = 5000;
/** Actions drawn in their own place (bar icons, footer): the rest are plain bar buttons. */
const PLACED: ReadonlySet<ActionId> = new Set<ActionId>(["cancel", "copy-resume", "done-manually", "done-when", "effort", "model", "open", "priority", "send", "spec-answers", "start", "wont"]);

export class TiDrawer extends HTMLElement {
  #detail: null | TaskDetail = null;
  #id: null | string = null;
  #opener: HTMLElement | null = null;
  #stops: (() => void)[] = [];
  #transcript: null | Transcript = null;
  #transcriptOf: null | string = null;
  readonly #pickerCache = new Map<string, { element: HTMLElement; key: string }>();
  /** The session the card's continues after a handoff, shown above. */
  #earlier: null | Transcript = null;
  #isBusy = false;
  /** The action a first click armed (Done, Delete): a second one within ARMED_MS posts it. */
  #armed: ActionId | null = null;
  #armTimer: ReturnType<typeof setTimeout> | undefined;
  #signature = "";
  #done: HTMLElement | null = null;
  readonly #parts = new PartsPanel(async () => { if (this.#id !== null) await this.#refresh(this.#id); });
  readonly #details = new DetailsPanel();
  readonly #box = messageBox("send");
  readonly #note = h("p", { attrs: { "aria-live": "polite", role: "status" }, class: "session-note" });
  readonly #head = h("div", { attrs: { "data-slot": "head" }, class: "drawer-head" });
  readonly #actions = h("div", { class: "drawer-actions" }, h("span", { attrs: { "data-slot": "pickers" } }), h("span", { attrs: { "data-slot": "buttons" } }));
  readonly #bar = h("div", { class: "drawer-bar" }, this.#head, this.#note, this.#actions);
  readonly #feed = h("div", { attrs: { "data-slot": "feed" } });
  readonly #doneSlot = h("div", { class: "drawer-done-slot" });
  readonly #sendLine = h("div", { class: "send-line" });
  readonly #footer = h("footer", { class: "drawer-send" }, this.#details.panel, this.#doneSlot, this.#bar, this.#sendLine);

  #action(id: ActionId): Action | undefined {
    return this.#detail?.card.actions.find((action) => action.id === id);
  }

  #build(): void {
    this.#box.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) this.#send();
    });
    const onKey = (event: KeyboardEvent): void => {
      if (event.key === "Tab") trapTab(event, this);
      if (event.key !== "Escape") return;
      event.stopPropagation();
      this.close();
    };
    const aside = h(
      "aside",
      { attrs: { "aria-labelledby": "drawer-title", "aria-modal": "true", role: "dialog", tabindex: -1 }, class: "drawer session-drawer", on: { keydown: onKey } },
      h("div", { class: "drawer-scroll" }, this.#feed),
      this.#footer,
    );
    this.replaceChildren(h("div", { class: "scrim", on: { click: () => { this.close(); } } }), aside);
  }

  async #refresh(id: string): Promise<void> {
    try {
      const detail = await getJson(routes.task(id), taskDetail);
      if (this.#id !== id) return;
      this.#detail = detail;
      this.#paint();
    } catch (error) {
      if (this.#id !== id) return;
      this.#head.replaceChildren(h("p", { attrs: { role: "alert" }, class: "banner", text: `Cannot load task ${id}: ${errorText(error)}` }));
    }
  }

  /**
   * The transcript of the card's session, or the note's text while it has none. After a handoff the session it
   * continues shows above it (`previous_session_id`, or the one shown on a swap), so what kuhy sent just before
   * it does not vanish (1a0b134a-0: "I send the message ... it did not appear").
   */
  #paintFeed(detail: TaskDetail): void {
    const sessionId = detail.session_id;
    if (sessionId === null) {
      this.#dropTranscripts();
      this.#feed.replaceChildren(h("div", { class: "note-body" }, renderMarkdown(detail.body)));
      return;
    }
    if (this.#transcriptOf === sessionId) return;
    const previousId = detail.previous_session_id;
    const earlier = this.#transcript ?? (previousId === null ? null : new Transcript(previousId));
    if (this.#earlier !== earlier) this.#earlier?.close();
    this.#earlier = earlier;
    this.#transcript = new Transcript(sessionId);
    this.#transcriptOf = sessionId;
    if (earlier === null) {
      this.#feed.replaceChildren(this.#transcript.element);
    } else {
      // left open: it stops asking once its turn is over; the drawer's close closes it
      this.#feed.replaceChildren(earlier.element, h("p", { class: "card-meta handoff-note", text: "Continued in a new session (handoff):" }), this.#transcript.element);
      earlier.open();
    }
    this.#transcript.open();
  }

  #dropTranscripts(): void {
    this.#earlier?.close();
    this.#earlier = null;
    this.#transcript?.close();
    this.#transcript = null;
    this.#transcriptOf = null;
  }

  #paint(): void {
    const detail = this.#detail;
    if (detail === null) return;
    const signature = JSON.stringify([detail, this.#armed, this.#isBusy]);
    if (signature === this.#signature) return;
    this.#signature = signature;
    this.#paintFeed(detail);
    const card = detail.card;
    const modelAction = this.#action("model");
    // the model shows once: in its picker, or here when the card has none (kuhy, 2026-12-16)
    const model = modelAction?.choices === undefined ? modelLabel(modelAction) : null;
    const meta = [STATUS_LABEL[card.status], card.repo ?? "no repo", ...(model === null ? [] : [model])];
    this.#head.replaceChildren(
      h("h2", { attrs: { id: "drawer-title" }, class: "drawer-title", text: card.title }),
      h("p", { class: "card-meta", text: meta.join(" · ") }),
    );
    const parts = this.#parts.render(card);
    const toggle = this.#details.fill([parts.childElementCount > 0 ? parts : null]);
    this.#slot("buttons", [...(toggle === null ? [] : [toggle]), ...this.#barButtons(detail)]);
    this.#paintFooter();
  }

  #barButtons(detail: TaskDetail): HTMLButtonElement[] {
    const buttons: HTMLButtonElement[] = [];
    const add = (id: ActionId, make: (action: Action) => HTMLButtonElement): void => {
      const action = this.#action(id);
      if (action !== undefined) buttons.push(withReason(make(action), action));
    };
    add("open", (action) => iconButton("terminal", action.label, {}, () => void this.#post(action)));
    add("copy-resume", (action) => {
      const text = action.value ?? detail.resume_command;
      return iconButton("copy", action.label, {}, () => void (text === null ? showToast("There is no resume command yet.", "error") : copyText(text)));
    });
    add("start", (action) => this.#textButton(action, action.label));
    for (const action of detail.card.actions) {
      if (!PLACED.has(action.id)) buttons.push(withReason(this.#textButton(action, action.label), action));
    }
    add("done-manually", (action) => this.#textButton(action, this.#armed === action.id ? "Confirm done" : "Done"));
    // one trash icon: Cancel stops a run, Won't do closes a card that never ran
    add(this.#action("cancel") === undefined ? "wont" : "cancel", (action) => trashButton(action, this.#armed === action.id, () => void this.#activate(action)));
    buttons.push(iconButton("close", "Close", { "data-close": true }, () => { this.close(); }));
    return buttons;
  }

  #textButton(action: Action, text: string): HTMLButtonElement {
    return h("button", { attrs: { "data-armed": this.#armed === action.id ? "true" : null, type: "button" }, class: "btn", on: { click: () => void this.#activate(action) }, text });
  }

  /** The bottom line's pickers (kept while running, 7d988c9f-0); the box and arrow while it takes messages. */
  #paintFooter(): void {
    this.#slot("pickers", this.#pickers());
    const send = this.#action("send");
    const arrow = send === undefined ? null : withReason(sendArrow(() => { this.#send(); }), send);
    if (arrow === null) this.#sendLine.replaceChildren();
    else if (this.#box.parentElement === this.#sendLine) this.#sendLine.lastElementChild?.replaceWith(arrow); // the box keeps focus
    else this.#sendLine.replaceChildren(this.#box, arrow);
    const done = this.#action("done-when");
    if (done === undefined) this.#done = null;
    else this.#done ??= doneField(done, (text) => void this.#post(done, text));
    if (this.#doneSlot.firstElementChild !== this.#done) this.#doneSlot.replaceChildren(...(this.#done === null ? [] : [this.#done]));
  }

  /** The card's pickers; an unchanged one is the same element, so an open select stays open. */
  #pickers(): HTMLElement[] {
    return (["model", "effort", "priority"] as const).flatMap((id) => {
      const action = this.#action(id);
      if (action?.choices === undefined) return [];
      const key = JSON.stringify(action);
      const kept = this.#pickerCache.get(id);
      if (kept?.key === key) return [kept.element];
      const element = picker(action, (value) => void this.#post(action, value));
      this.#pickerCache.set(id, { element, key });
      return [element];
    });
  }

  /** Puts `children` in a slot of the bottom line unless they are there already. */
  #slot(name: string, children: readonly HTMLElement[]): void {
    const slot = this.#actions.querySelector(`[data-slot="${name}"]`);
    if (slot === null) return;
    const same = slot.children.length === children.length && children.every((child, index) => slot.children[index] === child);
    if (!same) slot.replaceChildren(...children);
  }

  /** Says why a disabled action can't run; true when disabled. */
  #refused(action: Action): boolean {
    if (action.enabled) return false;
    this.#note.textContent = `${action.label}: ${action.reason ?? "not available now"}`;
    if (action.id === "start") focusDone(this.#done);
    return true;
  }

  #send(): void {
    const send = this.#action("send");
    if (send === undefined || this.#refused(send)) return;
    if (this.#box.value.trim() === "") {
      this.#note.textContent = "Write a message first.";
      return;
    }
    void this.#post(send);
  }

  async #activate(action: Action): Promise<void> {
    if (this.#refused(action)) return;
    if (action.waits !== undefined && !(await isStartConfirmed(action.waits))) return; // T2583: a higher card waits
    if (action.confirm === true && this.#armed !== action.id) {
      this.#arm(action.id);
      return;
    }
    this.#arm(null);
    await this.#post(action);
  }

  #arm(id: ActionId | null): void {
    clearTimeout(this.#armTimer);
    this.#armed = id;
    if (id !== null) this.#armTimer = setTimeout(() => { this.#arm(null); }, ARMED_MS);
    this.#paint();
  }

  async #post(action: Action, value = action.value): Promise<void> {
    const csrf = csrfToken();
    const id = this.#id;
    if (id === null || this.#isBusy || this.#refused(action)) return;
    if (csrf === null) {
      showToast("This page has no CSRF token (index.html was not stamped by the server). Reload it from the server.", "error");
      return;
    }
    this.#isBusy = true;
    this.#note.textContent = "…";
    try {
      const text = this.#box.value.trim();
      await postAction(id, action.id, { model: value, text }, csrf);
      // a pick names what it set: "Model: done" said nothing (kuhy, 2026-12-20, b5c887e4-0)
      this.#note.textContent = `${action.label}: ${action.choices?.find((choice) => choice.id === value)?.label ?? "done"}`;
      if (action.id === "send") {
        this.#box.value = "";
        fitBox(this.#box);
        this.#transcript?.kick(text);
      }
    } catch (error) {
      this.#note.textContent = errorText(error);
    } finally {
      this.#isBusy = false;
      if (this.#id === id) await this.#refresh(id);
      this.dispatchEvent(new CustomEvent("task-changed", { bubbles: true }));
    }
  }

  open(id: string, opener: HTMLElement | null = null): void {
    this.close(false);
    this.#id = id;
    this.#opener = opener;
    this.#detail = null;
    this.#signature = "";
    this.#done = null;
    this.#parts.reset();
    this.#details.reset();
    this.#armed = null;
    this.#box.value = "";
    fitBox(this.#box);
    this.#note.textContent = "";
    this.hidden = false;
    this.#build();
    this.#head.replaceChildren(loader(`Loading task ${id} from ${routes.task(id)}…`));
    this.querySelector<HTMLElement>(".drawer")?.focus();
    this.#stops = [poll(() => this.#refresh(id), DETAIL_POLL_MS)];
  }

  close(shouldNotify = true): void {
    for (const stop of this.#stops) stop();
    this.#stops = [];
    clearTimeout(this.#armTimer);
    this.#dropTranscripts();
    const opener = this.#opener;
    this.#id = null;
    this.#detail = null;
    this.#opener = null;
    this.hidden = true;
    this.replaceChildren();
    for (const part of [this.#head, this.#feed, this.#doneSlot]) part.replaceChildren();
    for (const slot of this.#actions.children) slot.replaceChildren();
    this.#details.reset();
    if (!shouldNotify) return;
    this.dispatchEvent(new CustomEvent("drawer-close", { bubbles: true }));
    if (opener?.isConnected === true) opener.focus();
  }
}

export function defineDrawer(): void {
  if (!customElements.get("ti-drawer")) customElements.define("ti-drawer", TiDrawer);
}

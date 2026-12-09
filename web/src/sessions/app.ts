/** <sessions-app>: loads and polls the list, keeps the query in the hash, and wires the toolbar, the bulk bar and the table. */
import type { Action } from "@/sessions/api";
import type { Item, Query } from "@/sessions/model";
import type { Outcome } from "@/sessions/parts";
import type { MutationResult, Session, SessionList } from "@/sessions/schemas";

import { icon, iconButton } from "@/components/icons";
import { csrfToken } from "@/lib/boot";
import { h } from "@/lib/dom";
import { errorText } from "@/lib/http";
import { poll } from "@/lib/poller";
import { createPhoneTools, type PhoneTools } from "@/phone/phone-tools";
import { bulkBar, type Perform } from "@/sessions/actions";
import { loadSessions, postSessions } from "@/sessions/api";
import { Compose, NewSession } from "@/sessions/compose";
import { label, talk } from "@/sessions/labels";
import { EMPTY_QUERY, readQuery, selectedIds, visibleItems, writeQuery } from "@/sessions/model";
import { DISARM } from "@/sessions/parts";
import { loadState, type StateMap, toMap } from "@/sessions/state";
import { renderTable, type SortName } from "@/sessions/table";
import { renderToolbar } from "@/sessions/toolbar";
import { Transcript } from "@/sessions/transcript";
import { cycleSort } from "@/usage/table-model";

export const POLL_MS = 10_000;
const BULK = "bulk";

/** One session's talk panel: the transcript (opened by its button) and the prompt box; it outlives the table's redraws. */
interface Talk {
  compose: Compose;
  element: HTMLElement;
  toggle: HTMLButtonElement;
  transcript: Transcript;
}

function outcomeKind(result: MutationResult): Outcome["kind"] {
  if (result.ok) return "ok";
  return result.refused ? "refused" : "failed";
}

export class SessionsApp extends HTMLElement {
  #anchor: null | string = null;
  #busy = false;
  #data: null | SessionList = null;
  #error: null | string = null;
  #isDeferred = false;
  #items: Item[] = [];
  readonly #host = h("main", { attrs: { "aria-live": "polite" }, class: "main" });
  #open = new Set<string>();
  #phone: PhoneTools | undefined;
  #outcomes = new Map<string, Outcome>();
  #query: Query = EMPTY_QUERY;
  #selected = new Set<string>();
  #signature = "";
  /** What each session left outside itself; read once per page load, never on the poll. */
  #state: StateMap = new Map();
  #stop: (() => void) | undefined;
  readonly #talks = new Map<string, Talk>();
  readonly #newSession = new NewSession({ onCreated: (id) => { void this.#created(id); } });
  readonly #toolbar = renderToolbar((next) => { this.#setQuery(next); });

  readonly #onHash = (): void => {
    this.#query = readQuery(globalThis.location.hash);
    this.#render();
  };

  readonly #refresh = async (): Promise<void> => {
    try {
      const list = await loadSessions();
      const signature = JSON.stringify(list.sessions);
      // An unchanged list keeps the DOM as it is, so an armed delete or a half-typed filter survives the poll.
      if (signature === this.#signature && this.#error === null) return;
      this.#signature = signature;
      this.#data = list;
      // Send and stop follow the server at once, even while a held redraw keeps the rows as they are.
      for (const session of list.sessions) this.#talks.get(session.id)?.compose.update(session);
      this.#error = null;
    } catch (error) {
      this.#error = errorText(error);
    }
    // A redraw would disarm a delete or drop the focus: hold it back until neither is in play (`#applyHeld`).
    if (this.#isHeld()) this.#isDeferred = true;
    else this.#render();
  };

  readonly #applyHeld = (): void => {
    if (this.#isDeferred && !this.#isHeld()) this.#render();
  };

  readonly #perform: Perform = async (action: Action, body: Record<string, unknown>, key: string) => {
    const csrf = csrfToken();
    if (csrf === null) {
      this.#outcomes.set(key, { kind: "failed", summary: label.noToken });
      this.#render();
      return;
    }
    this.#busy = true;
    this.#outcomes.delete(key);
    this.#render();
    let outcome: Outcome;
    try {
      const result = await postSessions(action, body, csrf);
      outcome = { kind: outcomeKind(result), summary: [result.summary, result.ok ? "" : result.stderr].filter(Boolean).join("\n") };
      if (action !== "resume" && result.ok) {
        if (key === BULK) this.#selected.clear();
        this.#signature = "";
        await this.#refresh();
      }
    } catch (error) {
      outcome = { kind: "failed", summary: errorText(error) };
    }
    this.#busy = false;
    this.#outcomes.set(key, outcome);
    this.#render();
  };

  /** One read of the outside-the-session state per page load: it may take seconds cold, so the list never waits for it. */
  async #loadState(): Promise<void> {
    try {
      this.#state = toMap(await loadState());
    } catch {
      return;
    }
    this.#render();
  }

  #setQuery(next: Query): void {
    this.#query = next;
    globalThis.history.replaceState(null, "", `${globalThis.location.pathname}${globalThis.location.search}${writeQuery(next)}`);
    this.#render();
  }

  #select(id: string, isRange: boolean): void {
    const ids = this.#items.map((item) => item.id);
    const from = this.#anchor === null ? -1 : ids.indexOf(this.#anchor);
    if (isRange && from >= 0) {
      const to = ids.indexOf(id);
      const range = ids.slice(Math.min(from, to), Math.max(from, to) + 1);
      for (const picked of range) this.#selected.add(picked);
    } else if (this.#selected.has(id)) this.#selected.delete(id);
    else this.#selected.add(id);
    this.#anchor = id;
    this.#render();
  }

  #selectAll(): void {
    const isAll = this.#items.every((item) => this.#selected.has(item.id));
    this.#selected = new Set(isAll ? [] : this.#items.map((item) => item.id));
    this.#render();
  }

  #toggle(id: string): void {
    if (this.#open.delete(id)) this.#talks.get(id)?.transcript.close();
    else this.#open.add(id);
    this.#render();
  }

  #panel(item: Session): HTMLElement {
    let found = this.#talks.get(item.id);
    if (found === undefined) {
      const transcript = new Transcript(item.id, { onIdle: () => { void this.#reload(); } });
      const compose = new Compose(item, { onOpen: (id) => { this.#reveal(id); }, onTurn: (id, action) => { void this.#turned(id, action); } });
      const toggle = iconButton("log", talk.transcript, { "aria-expanded": false, "data-transcript-toggle": item.id }, () => {
        if (transcript.isOpen) transcript.close();
        else transcript.open();
        toggle.setAttribute("aria-expanded", String(transcript.isOpen));
      });
      found = { compose, element: h("div", { class: "talk" }, toggle, transcript.element, compose.element), toggle, transcript };
      this.#talks.set(item.id, found);
    }
    found.compose.update(item);
    return found.element;
  }

  async #reload(): Promise<void> {
    this.#signature = "";
    await this.#refresh();
  }

  /** A send or stop went through: the row changes (running, send disabled), and the transcript follows the turn. */
  async #turned(id: string, action: "send" | "stop"): Promise<void> {
    const found = this.#talks.get(id);
    if (action === "send" || found?.transcript.isOpen === true) {
      found?.transcript.kick();
      found?.toggle.setAttribute("aria-expanded", "true");
    }
    await this.#reload();
  }

  /** Expands a session's row (the continuation link, a new session); a filter that hides it gives way to a search for its id. */
  #reveal(id: string): HTMLElement | undefined {
    this.#open.add(id);
    this.#render();
    if (this.#items.every((item) => item.id !== id)) this.#setQuery({ ...EMPTY_QUERY, q: id, showDone: true });
    const row = this.#host.querySelector<HTMLElement>(`tr[data-id="${CSS.escape(id)}"]`) ?? undefined;
    row?.scrollIntoView?.({ block: "nearest" });
    return row;
  }

  async #created(id: string): Promise<void> {
    await this.#reload();
    this.#reveal(id);
    const found = this.#talks.get(id);
    found?.transcript.kick();
    found?.toggle.setAttribute("aria-expanded", "true");
  }

  #sort(key: SortName, isExtend: boolean): void {
    this.#setQuery({ ...this.#query, sort: cycleSort(this.#query.sort, key, isExtend) });
  }

  /** An armed delete, or the focus on a control of the table or bulk bar: what a redraw would destroy. */
  #isHeld(): boolean {
    return this.#host.querySelector("[data-armed]") !== null || this.#host.contains(document.activeElement);
  }

  #render(): void {
    this.#isDeferred = false;
    const top = this.#host.scrollTop;
    const data = this.#data;
    this.#toolbar.sync(data?.sessions ?? [], this.#query, 0);
    if (data === null) {
      this.#host.replaceChildren(this.#error === null ? h("span", { attrs: { "aria-label": label.loading, role: "progressbar", title: label.loading }, class: "spinner" }) : this.#failure(this.#error));
      return;
    }
    const nowMs = Date.now();
    this.#items = visibleItems(data.sessions, this.#query, nowMs);
    const listed = new Set(data.sessions.map((session) => session.id));
    this.#selected = this.#selected.intersection(listed);
    for (const [id, gone] of this.#talks) {
      if (listed.has(id)) continue;
      gone.transcript.close();
      this.#talks.delete(id);
    }
    const scrolls = [...this.#talks.values()].map((kept) => kept.transcript.keepScroll());
    this.#toolbar.sync(data.sessions, this.#query, this.#items.length);
    const ids = selectedIds(this.#selected, this.#items);
    const isBulk = ids.length > 0 || this.#outcomes.has(BULK);
    const commands = (): string => this.#items.filter((item) => this.#selected.has(item.id)).map((item) => item.resume_command).join("\n");
    const blocked = this.#items.find((item) => this.#selected.has(item.id) && !item.movable);
    const moveBlock = blocked === undefined ? null : (blocked.move_reason ?? label.handoff);
    this.#host.replaceChildren(
      ...[
        this.#error !== null && this.#failure(this.#error),
        isBulk && bulkBar({ commands, ids, isBusy: this.#busy, moveBlock, onClear: () => { this.#clearSelection(); }, outcome: this.#outcomes.get(BULK) }, this.#perform),
        renderTable({
          isBusy: this.#busy,
          items: this.#items,
          nowMs,
          onSelect: (id, isRange) => { this.#select(id, isRange); },
          onSelectAll: () => { this.#selectAll(); },
          onSort: (key, isExtend) => { this.#sort(key, isExtend); },
          onToggle: (id) => { this.#toggle(id); },
          open: this.#open,
          outcomes: this.#outcomes,
          panel: (item) => this.#panel(item),
          perform: this.#perform,
          query: this.#query,
          selected: this.#selected,
          state: this.#state,
        }),
      ].filter((part) => part !== false),
    );
    this.#host.scrollTop = top;
    for (const restore of scrolls) restore();
  }

  #clearSelection(): void {
    this.#selected.clear();
    this.#outcomes.delete(BULK);
    this.#render();
  }

  #failure(message: string): HTMLElement {
    const retry = iconButton("retry", label.reload, {}, () => { void this.#refresh(); });
    return h("p", { attrs: { "aria-label": message, role: "alert", title: message }, class: "failure" }, icon("failed"), retry);
  }

  connectedCallback(): void {
    this.#query = readQuery(globalThis.location.hash);
    const back = h("a", { attrs: { "aria-label": "todoImplementer", href: "/", title: "todoImplementer" }, class: "icon-btn btn back" });
    back.append(icon("back"));
    this.#phone = createPhoneTools();
    this.replaceChildren(h("header", { class: "head" }, back, this.#newSession.opener, this.#phone.el, this.#newSession.panel), this.#toolbar.el, this.#host);
    globalThis.addEventListener("hashchange", this.#onHash);
    this.#host.addEventListener("focusout", () => { setTimeout(this.#applyHeld, 0); });
    this.#host.addEventListener(DISARM, this.#applyHeld);
    this.#render();
    this.#stop = poll(this.#refresh, POLL_MS);
    void this.#loadState();
  }

  disconnectedCallback(): void {
    globalThis.removeEventListener("hashchange", this.#onHash);
    this.#stop?.();
    this.#phone?.dispose();
    for (const kept of this.#talks.values()) kept.transcript.close();
  }
}

export function defineSessions(): void {
  if (customElements.get("sessions-app") === undefined) customElements.define("sessions-app", SessionsApp);
}

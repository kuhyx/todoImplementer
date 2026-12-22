/** <ti-app>: owns the polling loops, the URL hash and the wiring between usage strip, toolbar, board and drawer. */
import { renderBoard } from "@/components/board-columns";
import { defineDrawer, TiDrawer } from "@/components/drawer";
import { loader } from "@/components/feedback";
import { iconButton } from "@/components/icons";
import { defineNewTask, TiNewTask } from "@/components/new-task";
import { defineSession, TiSession } from "@/components/session-drawer";
import { createToolbar, type Toolbar } from "@/components/toolbar";
import { renderUsage } from "@/components/usage-strip";
import { buildView } from "@/lib/board-model";
import { pageBuildName } from "@/lib/boot";
import { h, must } from "@/lib/dom";
import { DEFAULT_STATE, formatHash, parseHash, type ViewState } from "@/lib/hash-state";
import { errorText, getJson } from "@/lib/http";
import { poll } from "@/lib/poller";
import { routes } from "@/lib/routes";
import { type Board, board as boardSchema, type Usage, usage as usageSchema } from "@/lib/schemas";
import { createPhoneTools, type PhoneTools } from "@/phone/phone-tools";
import { NewSession } from "@/sessions/compose";
import { boardModels } from "@/sessions/models";
import { defineTrack, TiTrack } from "@/track/track";

export const BOARD_POLL_MS = 3000;
export const USAGE_POLL_MS = 10_000;
const nowSeconds = (): number => Math.floor(Date.now() / 1000);

export class TiApp extends HTMLElement {
  /** Search, repo and sort sit behind this button (kuhy, 2026-11-20: the top bar takes too much space). */
  readonly #advanced = iconButton("search", "Advanced: search, repo, sort", { "aria-expanded": "false", "data-advanced": "" }, () => {
    this.#advancedOpen = !this.#advancedOpen;
    this.#syncAdvanced();
  });
  #advancedOpen = false;
  #board: Board | null = null;
  #boardError: null | string = null;
  #boardHost = h("main", { attrs: { "aria-live": "off" }, class: "board-host" }, loader(`Loading the board from ${routes.board}…`));
  readonly #drawer = new TiDrawer();
  readonly #session = new TiSession();
  readonly #newTask = new TiNewTask();
  /** A new Claude Code session in one repo's checkout (POST /api/sessions/new); its card opens once the board lists it. */
  readonly #newSession = new NewSession({ onCreated: (id) => { this.#pendingSession = id; void this.#loadBoard(); } }, "terminal");
  #pendingSession: null | string = null;
  #phone: null | PhoneTools = null;
  readonly #track = new TiTrack();
  #signature = "";
  #state: ViewState = DEFAULT_STATE;
  #stops: (() => void)[] = [];
  readonly #toolbar: Toolbar = createToolbar({
    onChange: (patch) => {
      this.#setState({ ...this.#state, ...patch }, "replace");
    },
  });
  #usage: null | Usage = null;
  #usageError: null | string = null;
  readonly #usageBody = h("div", { class: "usage-body" });
  readonly #usageHost = h("header", { class: "usage-host" });

  readonly #onHash = (): void => {
    this.#state = parseHash(location.hash);
    this.#paintBoard(true);
    this.#syncDrawer(null);
    this.#syncView();
  };

  #setState(next: ViewState, mode: "push" | "replace", opener: HTMLElement | null = null): void {
    this.#state = next;
    const hash = formatHash(next);
    const url = `${location.pathname}${location.search}${hash}`;
    if (mode === "push") history.pushState(null, "", url);
    else history.replaceState(null, "", url);
    this.#paintBoard(true);
    this.#syncDrawer(opener);
    this.#syncView();
  }

  /** The tracking view of an umbrella replaces the toolbar and the board (CSS keys off `data-view`); the usage strip stays. */
  #syncView(): void {
    const { umbrella } = this.#state;
    this.dataset.view = umbrella === null ? "board" : "umbrella";
    this.#track.hidden = umbrella === null;
    this.#track.show(umbrella);
  }

  #syncDrawer(opener: HTMLElement | null): void {
    const drawer = this.#drawer;
    const { task } = this.#state;
    if (task === null) {
      if (!drawer.hidden) drawer.close(false);
    } else if (drawer.hidden || drawer.dataset.task !== task) {
      drawer.dataset.task = task;
      drawer.open(task, opener);
    }
  }

  async #loadBoard(): Promise<void> {
    try {
      const board = await getJson(routes.board, boardSchema);
      this.#boardError = null;
      this.#board = board;
      this.#newSession.models = boardModels(board.tasks);
    } catch (error) {
      this.#boardError = errorText(error);
    }
    this.#paintUsage();
    this.#paintBoard(false);
    if (this.#drawer.hidden) this.#syncDrawer(null);
    this.#syncSession(null);
    this.#openPending();
  }

  /** The session just created opens as soon as the board lists it (its transcript may take a poll or two). */
  #openPending(): void {
    const id = this.#pendingSession;
    if (id === null || this.#board?.sessions?.some((session) => session.id === id) !== true) return;
    this.#pendingSession = null;
    this.#syncSession(id);
  }

  /** Show the session `id` (a board click), or refresh the open one from the new board; gone from it, it closes. */
  #syncSession(id: null | string): void {
    const wanted = id ?? this.#session.sessionId;
    if (wanted === null) return;
    const found = this.#board?.sessions?.find((session) => session.id === wanted);
    if (found === undefined) this.#session.hide();
    else this.#session.show(found);
  }

  async #loadUsage(): Promise<void> {
    try {
      this.#usage = await getJson(routes.usage, usageSchema);
      this.#usageError = null;
    } catch (error) {
      this.#usageError = `Usage numbers unavailable: ${errorText(error)}`;
    }
    this.#paintUsage();
  }

  #staleReason(): null | string {
    if (this.#boardError !== null) return `Board not refreshed: ${this.#boardError}`;
    const reported = this.#board?.error;
    return reported ? `Todo notes unavailable (${reported.code}): ${reported.message}. These cards are the last known ones.` : null;
  }

  #paintUsage(): void {
    const stale = this.#staleReason();
    this.#boardHost.toggleAttribute("data-stale", stale !== null);
    this.#usageBody.replaceChildren(renderUsage(this.#usage, this.#board, stale ?? this.#usageError, pageBuildName(), nowSeconds()));
  }

  #paintBoard(isForced: boolean): void {
    const board = this.#board;
    if (board === null) return;
    this.#syncAdvanced();
    this.#toolbar.update(board, this.#state);
    this.#newTask.repos = board.repos;
    this.#newTask.defaultRepo = this.#state.repo;
    const now = nowSeconds();
    const signature = JSON.stringify([board, this.#state.q, this.#state.repo, this.#state.sort, this.#state.col, Math.floor(now / 60)]);
    if (!isForced && signature === this.#signature) return;
    this.#signature = signature;
    const scrolls = this.#bodies().map((body) => body.scrollTop);
    const focused = document.querySelector<HTMLElement>(":focus")?.dataset.id;
    this.#boardHost.replaceChildren(
      renderBoard(buildView(board, this.#state), this.#state, now, {
        onColumn: (col) => { this.#setState({ ...this.#state, col }, "replace"); },
        onOpen: (id) => { this.#setState({ ...this.#state, task: id }, "push", this.#boardHost.querySelector<HTMLElement>(`[data-id="${CSS.escape(id)}"]`)); },
        onSession: (id) => { this.#syncSession(id); },
      }),
    );
    for (const [index, body] of this.#bodies().entries()) body.scrollTop = scrolls[index] ?? 0;
    if (focused) this.#boardHost.querySelector<HTMLElement>(`[data-id="${CSS.escape(focused)}"]`)?.focus();
  }

  /** Open while asked for, and always while the link filters (a filter is never invisible). */
  #syncAdvanced(): void {
    const isShown = this.#board !== null && (this.#advancedOpen || this.#state.q !== "" || this.#state.repo !== "");
    this.#toolbar.el.hidden = !isShown;
    this.#advanced.setAttribute("aria-expanded", String(isShown));
  }

  #bodies(): HTMLElement[] {
    return [...this.#boardHost.querySelectorAll<HTMLElement>(".col")].map((col) => must(col, ".col-body"));
  }

  connectedCallback(): void {
    this.#state = parseHash(location.hash);
    this.#drawer.hidden = true;
    this.#drawer.addEventListener("drawer-close", () => {
      this.#setState({ ...this.#state, task: null }, "replace");
    });
    this.#drawer.addEventListener("task-changed", () => void this.#loadBoard());
    this.#session.hidden = true;
    this.#session.onClose = () => { this.#session.hide(); };
    this.#session.onChanged = () => void this.#loadBoard();
    this.addEventListener("credits-changed", () => void this.#loadBoard());
    this.#newTask.addEventListener("task-created", (event) => {
      this.#setState({ ...this.#state, task: (event as CustomEvent<{ id: string }>).detail.id }, "push");
      void this.#loadBoard();
    });
    this.#track.addEventListener("track-close", () => {
      this.#setState({ ...this.#state, umbrella: null }, "push");
    });
    this.#phone = createPhoneTools();
    this.#usageHost.replaceChildren(this.#usageBody, this.#advanced, this.#newTask, this.#newSession.opener, this.#phone.el, this.#newSession.panel);
    this.append(this.#usageHost, this.#toolbar.el, this.#boardHost, this.#track, this.#drawer, this.#session);
    this.#syncView();
    this.#paintUsage();
    this.#toolbar.el.hidden = true;
    addEventListener("hashchange", this.#onHash);
    this.#stops = [poll(() => this.#loadBoard(), BOARD_POLL_MS), poll(() => this.#loadUsage(), USAGE_POLL_MS)];
  }

  disconnectedCallback(): void {
    removeEventListener("hashchange", this.#onHash);
    this.#phone?.dispose();
    this.#phone = null;
    for (const stop of this.#stops) stop();
    this.#stops = [];
  }
}

export function defineApp(): void {
  defineDrawer();
  defineSession();
  defineNewTask();
  defineTrack();
  if (!customElements.get("ti-app")) customElements.define("ti-app", TiApp);
}

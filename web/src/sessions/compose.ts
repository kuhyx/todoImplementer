/**
 * Talking to a session from the page (DOCS-sessions-talk.md).
 * `Compose`, in an expanded row: a prompt box with the Send to Claude image strip (POST /api/upload, `{upload}`
 * refs), send (disabled with the server's `send_reason` as its title), stop while a page or phone turn runs, the
 * session's last model as a read-only chip, and the link to the session it went on in. `NewSession`: the page's
 * "new session" dialog, the add-task page's repo chooser (one repo), a model picker on the board's default, a
 * first prompt and images, POST /api/sessions/new. Every wait of 1 s or more shows a loader naming it.
 */
import type { Action } from "@/sessions/api";
import type { ModelChoice, MutationResult, Session } from "@/sessions/schemas";

import { loader, SLOW_MS } from "@/components/feedback";
import { icon, iconButton, type IconName } from "@/components/icons";
import { RepoChooser } from "@/components/new-task-chooser";
import { block } from "@/components/new-task-form";
import { SendImages } from "@/components/send-images";
import { csrfToken } from "@/lib/boot";
import { h } from "@/lib/dom";
import { errorText } from "@/lib/http";
import { routes } from "@/lib/routes";
import { actionUrl, loadRepos, postSessions } from "@/sessions/api";
import { talk } from "@/sessions/labels";
import { modelLabel } from "@/sessions/models";
import { type Outcome, outcomeGlyph } from "@/sessions/parts";
import { DEFAULT_MODEL, MODELS } from "@/sessions/schemas";

/** The contract's cap on images per send or new session. */
export const MAX_SEND_IMAGES = 20;

type Talk = Extract<Action, "new" | "send" | "stop">;

export function outcomeOf(result: MutationResult): Outcome {
  let kind: Outcome["kind"] = result.refused ? "refused" : "failed";
  if (result.ok) kind = "ok";
  return { kind, summary: [result.summary, result.ok ? "" : result.stderr].filter(Boolean).join("\n") };
}

/** Runs one talk POST (uploads first) with a loader after 1 s; answers the outcome, or null when it went through. */
abstract class Busy {
  protected busy: null | Talk = null;
  protected slow = false;
  protected waiting = "";
  protected outcome: Outcome | undefined;

  protected abstract paint(): void;

  protected async run(action: Talk, body: () => Promise<Record<string, unknown>>, images?: SendImages): Promise<MutationResult | null> {
    const csrf = csrfToken();
    if (csrf === null) {
      this.outcome = { kind: "failed", summary: talk.noToken };
      this.paint();
      return null;
    }
    this.busy = action;
    this.outcome = undefined;
    const timer = setTimeout(() => { this.slow = true; this.paint(); }, SLOW_MS);
    let answer: MutationResult | null = null;
    try {
      if (images !== undefined && images.count > 0) {
        this.waiting = `Uploading the attachments (POST ${routes.upload})…`;
        this.paint();
      }
      const references = images === undefined ? [] : await images.upload(csrf);
      this.waiting = this.waitText(action);
      this.paint();
      answer = await postSessions(action, { ...(await body()), ...(references.length > 0 && { images: references }) }, csrf);
      this.outcome = outcomeOf(answer);
    } catch (error) {
      this.outcome = { kind: "failed", summary: errorText(error) };
    }
    clearTimeout(timer);
    this.busy = null;
    this.slow = false;
    this.waiting = "";
    return answer?.ok === true ? answer : null;
  }

  protected waitText(action: Talk): string {
    const url = actionUrl(action);
    if (action === "new") return `Waiting for POST ${url}: the server starts claude in the repo's checkout…`;
    return action === "send" ? `Waiting for POST ${url}: the server starts the turn…` : `Waiting for POST ${url}: the turn is being stopped…`;
  }

  protected slot(): HTMLElement[] {
    return [
      ...(this.busy !== null && this.slow ? [loader(this.waiting)] : []),
      ...(this.outcome === undefined ? [] : [outcomeGlyph(this.outcome)]),
    ];
  }
}

export interface ComposeHost {
  /** The link to the continuation: open (expand) that row. */
  onOpen: (id: string) => void;
  /** A send or stop went through: reload the list and follow the transcript. */
  onTurn: (id: string, action: "send" | "stop") => void;
}

export class Compose extends Busy {
  #item: Session;
  readonly #host: ComposeHost;
  readonly #images = new SendImages();
  readonly #chip = h("span", { attrs: { title: talk.model }, class: "model-chip" });
  readonly #link = h("div", { class: "compose-link" });
  readonly #send: HTMLButtonElement;
  readonly #stop: HTMLButtonElement;
  readonly #slot = h("div", { class: "compose-slot" });
  readonly element: HTMLElement;

  constructor(item: Session, host: ComposeHost) {
    super();
    this.#item = item;
    this.#host = host;
    const box = this.#images.box;
    box.name = "session-prompt";
    box.placeholder = talk.promptBox;
    box.setAttribute("aria-label", talk.promptBox);
    box.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) void this.#submit();
    });
    this.#send = iconButton("send", talk.send, { "data-compose": "send" }, () => { void this.#submit(); });
    this.#stop = iconButton("stop", talk.stop, { "data-compose": "stop" }, () => { void this.#halt(); });
    this.element = h(
      "div",
      { attrs: { "data-compose": item.id }, class: "compose", on: { change: () => { this.paint(); }, click: () => { this.paint(); }, input: () => { this.paint(); }, paste: () => { this.paint(); } } },
      h("div", { class: "compose-head" }, this.#chip, this.#link),
      box,
      h("div", { class: "send-row" }, ...this.#images.nodes, this.#send, this.#stop, this.#slot),
    );
    this.paint();
  }

  /** The list's fresh row (each poll): send and stop follow what the server says now. */
  update(item: Session): void {
    this.#item = item;
    this.paint();
  }

  /** Why send cannot succeed now; null when it can. */
  problem(): null | string {
    if (this.busy === "send") return talk.sending;
    if (this.busy === "stop") return talk.stopping;
    if (!this.#item.send_ok) return this.#item.send_reason ?? talk.send;
    if (this.#images.box.value.trim() === "") return talk.emptyText;
    return this.#images.count > MAX_SEND_IMAGES ? talk.tooManyImages : null;
  }

  async #submit(): Promise<void> {
    if (this.problem() !== null) return;
    const { id } = this.#item;
    const text = this.#images.box.value;
    const answer = await this.run("send", () => Promise.resolve({ id, text }), this.#images);
    if (answer !== null) {
      this.#images.box.value = "";
      this.#images.clear();
    }
    this.paint();
    if (answer !== null) this.#host.onTurn(id, "send");
  }

  async #halt(): Promise<void> {
    if (this.busy !== null || !this.#item.stop_ok) return;
    const { id } = this.#item;
    const answer = await this.run("stop", () => Promise.resolve({ id }));
    this.paint();
    if (answer !== null) this.#host.onTurn(id, "stop");
  }

  protected paint(): void {
    const item = this.#item;
    block(this.#send, this.problem(), talk.send);
    this.#send.setAttribute("aria-busy", String(this.busy === "send"));
    this.#stop.hidden = !item.stop_ok;
    block(this.#stop, this.problem() === talk.sending || this.problem() === talk.stopping ? this.problem() : null, talk.stop);
    this.#chip.hidden = item.model === null;
    this.#chip.textContent = item.model === null ? "" : modelLabel(item.model);
    this.#chip.setAttribute("aria-label", `${talk.model}: ${item.model ?? ""}`);
    const next = item.continued_by;
    this.#link.replaceChildren(
      ...(next === null
        ? []
        : [h("button", { attrs: { "data-continuation": next.id, title: talk.continuedBy(next.title), type: "button" }, class: "btn continuation", on: { click: () => { this.#host.onOpen(next.id); } } }, icon("continuing"), h("span", { text: next.title === "" ? next.id.slice(0, 8) : next.title }))]),
    );
    this.#slot.replaceChildren(...this.slot());
  }
}

export interface NewSessionHost {
  /** The session started: list it, open its row and follow its transcript. */
  onCreated: (id: string) => void;
}

export class NewSession extends Busy {
  readonly #host: NewSessionHost;
  readonly #chooser: RepoChooser;
  readonly #images = new SendImages();
  readonly #models: HTMLElement;
  readonly #create: HTMLButtonElement;
  readonly #slot = h("div", { class: "compose-slot" });
  readonly #repoSlot = h("div", { class: "ns-repo-slot" });
  #model: string = DEFAULT_MODEL;
  #default: string = DEFAULT_MODEL;
  #shown = "";
  #repos: "loading" | "ready" | null | { error: string } = null;
  #reposSlow = false;
  readonly opener: HTMLButtonElement;
  readonly panel: HTMLElement;

  /** `glyph`: the opener's icon (the board's top bar already has a + for a new task). */
  constructor(host: NewSessionHost, glyph: IconName = "plus") {
    super();
    this.#host = host;
    this.opener = iconButton(glyph, talk.newSession, { "data-new-session": "open" }, () => { this.open(); });
    this.#chooser = new RepoChooser((isFolded) => {
      this.paint();
      if (isFolded) this.#images.box.focus();
    });
    // A session runs in one checkout: the chooser's "no repo" and "all repos" notes have no place here.
    for (const chip of this.#chooser.element.querySelectorAll<HTMLElement>("[data-scope]")) chip.hidden = true;
    const box = this.#images.box;
    box.name = "new-session-prompt";
    box.placeholder = talk.firstPromptBox;
    box.setAttribute("aria-label", talk.firstPromptBox);
    box.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) void this.#submit();
    });
    this.#models = h("div", { attrs: { "aria-label": talk.pickModel, role: "group" }, class: "model-picker" });
    this.models = MODELS;
    this.#create = iconButton("send", talk.create, { "data-new-session": "create" }, () => { void this.#submit(); });
    this.panel = h(
      "div",
      { attrs: { "aria-label": talk.newSession, "aria-modal": "true", hidden: true, role: "dialog" }, class: "ns-panel", on: { change: () => { this.paint(); }, click: () => { this.paint(); }, input: () => { this.paint(); }, keydown: (event) => { if (event.key === "Escape") this.close(); }, paste: () => { this.paint(); } } },
      h("div", { class: "ns-bar" }, icon("plus"), iconButton("close", talk.close, { "data-new-session": "close" }, () => { this.close(); })),
      this.#repoSlot,
      this.#chooser.element,
      this.#models,
      box,
      h("div", { class: "send-row" }, ...this.#images.nodes, this.#create, this.#slot),
    );
  }

  /** The picker's models: the board's own (the newest of each family, `boardModels`), else the built-in list. */
  set models(choices: readonly ModelChoice[]) {
    const ids = choices.map((model) => model.id).join(" ");
    if (ids === this.#shown) return; // the board polls: redraw only when the list changes
    this.#shown = ids;
    this.#default = choices.find((model) => model.note === "default")?.id ?? choices[0]?.id ?? DEFAULT_MODEL;
    if (choices.every((model) => model.id !== this.#model)) this.#model = this.#default;
    this.#models.replaceChildren(...choices.map((model) => {
      return h(
        "button",
        { attrs: { "aria-pressed": model.id === this.#model, "data-model": model.id, type: "button" }, class: "btn", on: { click: () => { this.#pick(model.id); } } },
        model.label,
        model.id === this.#default && h("span", { class: "choice-note", text: "default" }),
      );
    }));
  }

  open(): void {
    if (!this.panel.hidden) return;
    this.panel.hidden = false;
    if (this.#repos === null || typeof this.#repos === "object") void this.#loadRepos();
    this.paint();
    (this.#chooser.scope === "some" ? this.#images.box : this.#chooser.typed).focus();
  }

  close(): void {
    this.panel.hidden = true;
    this.opener.focus();
  }

  async #loadRepos(): Promise<void> {
    this.#repos = "loading";
    const timer = setTimeout(() => { this.#reposSlow = true; this.paint(); }, SLOW_MS);
    try {
      this.#chooser.repos = await loadRepos();
      this.#repos = "ready";
    } catch (error) {
      this.#repos = { error: errorText(error) };
    }
    clearTimeout(timer);
    this.#reposSlow = false;
    this.paint();
  }

  #pick(model: string): void {
    this.#model = model;
    for (const button of this.#models.querySelectorAll<HTMLElement>("[data-model]")) button.setAttribute("aria-pressed", String(button.dataset.model === model));
  }

  /** The one repo the session starts in, or why there is none to start in. */
  #repo(): { reason: string } | { repo: string } {
    if (this.#chooser.pending) return { reason: talk.pickTyped };
    const picked = this.#chooser.scope === "some" ? this.#chooser.targets() : [];
    const [repo] = picked;
    if (picked.length > 1) return { reason: talk.oneRepo };
    return repo === undefined || repo === null ? { reason: talk.pickRepo } : { repo };
  }

  /** Why create cannot succeed now; null when it can. */
  problem(): null | string {
    if (this.busy !== null) return "starting the session…";
    const repo = this.#repo();
    if ("reason" in repo) return repo.reason;
    if (this.#images.box.value.trim() === "") return talk.emptyText;
    return this.#images.count > MAX_SEND_IMAGES ? talk.tooManyImages : null;
  }

  async #submit(): Promise<void> {
    const repo = this.#repo();
    if (this.problem() !== null || !("repo" in repo)) return;
    const body = { model: this.#model, repo: repo.repo, text: this.#images.box.value };
    const answer = await this.run("new", () => Promise.resolve(body), this.#images);
    if (answer?.session != null) {
      this.#images.box.value = "";
      this.#images.clear();
      this.#chooser.reset("");
      this.#pick(this.#default);
      this.outcome = undefined;
      this.panel.hidden = true;
      this.#host.onCreated(answer.session);
    }
    this.paint();
  }

  protected paint(): void {
    block(this.#create, this.problem(), talk.create);
    this.#create.setAttribute("aria-busy", String(this.busy === "new"));
    block(this.opener, this.busy === null ? null : "starting the session…", talk.newSession);
    const repos = this.#repos;
    this.#repoSlot.replaceChildren(
      ...(repos === "loading" && this.#reposSlow ? [loader(talk.readingRepos)] : []),
      ...(repos !== null && typeof repos === "object" ? [h("p", { attrs: { "aria-label": repos.error, role: "alert", title: repos.error }, class: "failure" }, icon("failed"), iconButton("retry", "load again", {}, () => { void this.#loadRepos(); }))] : []),
    );
    this.#slot.replaceChildren(...this.slot());
  }
}

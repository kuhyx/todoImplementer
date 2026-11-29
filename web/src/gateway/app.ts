/**
 * <gateway-app>: the OmniRoute reconnect panel (T2636). One row per provider connection, failing first. An API-key
 * connection takes a new key (the server then runs the gateway's own test); any row can be tested again; an OAuth
 * login links the OmniRoute dashboard. Loaded once and on the reload button, never polled; a redraw keeps a
 * half-typed key (`data-keep`), and a sent key leaves the page with the request.
 *
 * Getting the key (T2639): every API-key row links the page where that provider makes keys, and a paste button
 * saves the copied key in one press. A row the board can sign in itself (`signIn`: Kilo's device code, OpenRouter's PKCE)
 * has a sign-in button: it opens the provider's approve page in a new tab and asks the board every few seconds
 * (and at once when this tab gets focus back) until the code is approved, denied or expired. Only a sign-in in
 * flight is ever polled.
 */
import type { Connection, Signin } from "@/gateway/schemas";

import { icon, iconButton, setIcon } from "@/components/icons";
import { loadConnections, postConnection, postSignin, type Verb } from "@/gateway/api";
import { label, STATE_ICON, stateLabel } from "@/gateway/labels";
import { csrfToken, restoreInputs, snapshotInputs } from "@/lib/boot";
import { h } from "@/lib/dom";
import { formatAgo } from "@/lib/format";
import { errorText } from "@/lib/http";

interface Outcome {
  isOk: boolean;
  text: string;
}

const isUp = (conn: Connection): boolean => conn.state === "ok" || conn.state === "cooling";
export const CHECK_MS = 3000;
const canPaste = (): boolean => {
  return (
    typeof navigator !== "undefined" &&
    "clipboard" in navigator &&
    typeof navigator.clipboard.readText === "function"
  );
};

export class GatewayApp extends HTMLElement {
  readonly #busy = new Set<string>();
  #dashboard = "";
  #error: null | string = null;
  readonly #host = h("main", { attrs: { "aria-live": "polite" }, class: "main" });
  #isLoaded = false;
  #isChecking = false;
  readonly #onFocus = (): void => { void this.#check(); };
  readonly #outcomes = new Map<string, Outcome>();
  #rows: Connection[] = [];
  readonly #signins = new Map<string, Signin>();
  #timer: ReturnType<typeof setTimeout> | undefined;

  readonly #refresh = async (): Promise<void> => {
    try {
      const list = await loadConnections();
      this.#rows = list.connections;
      this.#dashboard = list.dashboard;
      this.#isLoaded = true;
      this.#error = null;
    } catch (error) {
      this.#error = errorText(error);
    }
    this.#render();
  };

  async #send(conn: Connection, verb: Verb, body: Record<string, string>): Promise<void> {
    const csrf = csrfToken();
    if (csrf === null) {
      this.#outcomes.set(conn.id, { isOk: false, text: label.noToken });
      this.#render();
      return;
    }
    this.#busy.add(conn.id);
    this.#outcomes.delete(conn.id);
    this.#render();
    try {
      const fresh = await postConnection(conn.id, verb, body, csrf);
      this.#rows = this.#rows.map((row) => (row.id === fresh.id ? fresh : row));
      this.#outcomes.set(conn.id, { isOk: isUp(fresh), text: stateLabel(fresh) });
    } catch (error) {
      this.#outcomes.set(conn.id, { isOk: false, text: errorText(error) });
    }
    this.#busy.delete(conn.id);
    this.#render();
  }

  /** Ask the board once about every sign-in in flight; schedule the next ask while one still waits. */
  async #check(): Promise<void> {
    clearTimeout(this.#timer);
    this.#timer = undefined;
    const csrf = csrfToken();
    if (csrf === null || this.#isChecking || this.#signins.size === 0) return;
    this.#isChecking = true;
    for (const id of this.#signins.keys()) {
      try {
        this.#settle(id, await postSignin(id, "check", csrf));
      } catch (error) {
        this.#outcomes.set(id, { isOk: false, text: errorText(error) });
        const waiting = this.#signins.get(id);
        if ((waiting?.expires ?? Infinity) * 1000 < Date.now()) {
          this.#signins.delete(id);
          this.#outcomes.set(id, { isOk: false, text: label.signInLost });
        }
      }
    }
    this.#isChecking = false;
    this.#render();
    if (this.#signins.size > 0 && this.isConnected) this.#timer = setTimeout(() => { void this.#check(); }, CHECK_MS);
  }

  /** Take one answer about a sign-in: keep waiting, or end it with the fresh row or the reason. */
  #settle(id: string, got: Signin): void {
    if (got.state === "waiting") {
      this.#signins.set(id, got);
      return;
    }
    this.#signins.delete(id);
    const fresh = got.connection;
    if (fresh !== null && got.state === "done") {
      const rows = this.#rows.map((row) => (row.id === fresh.id ? fresh : row));
      this.#rows = rows;
      this.#outcomes.set(id, { isOk: isUp(fresh), text: stateLabel(fresh) });
      return;
    }
    this.#outcomes.set(id, { isOk: false, text: got.message === "" ? got.state : got.message });
  }

  /** Start the board's sign-in: the tab opens inside the click (no pop-up block), then goes to the approve page. */
  async #signIn(conn: Connection): Promise<void> {
    const csrf = csrfToken();
    if (csrf === null) {
      this.#outcomes.set(conn.id, { isOk: false, text: label.noToken });
      this.#render();
      return;
    }
    const tab = window.open("", "_blank");
    this.#busy.add(conn.id);
    this.#outcomes.delete(conn.id);
    this.#render();
    try {
      const got = await postSignin(conn.id, "signin", csrf);
      this.#settle(conn.id, got);
      if (tab !== null && got.state === "waiting") {
        tab.opener = null;
        tab.location.href = got.url;
      } else tab?.close();
    } catch (error) {
      tab?.close();
      this.#outcomes.set(conn.id, { isOk: false, text: errorText(error) });
    }
    this.#busy.delete(conn.id);
    this.#render();
    clearTimeout(this.#timer);
    if (this.#signins.size > 0) this.#timer = setTimeout(() => { void this.#check(); }, CHECK_MS);
  }

  /** Read the copied key and save it: one press after copying it on the provider's page. */
  async #paste(conn: Connection): Promise<void> {
    let key: string;
    try {
      const text = await navigator.clipboard.readText();
      key = text.trim();
    } catch {
      this.#outcomes.set(conn.id, { isOk: false, text: label.pasteDenied });
      this.#render();
      return;
    }
    if (key === "" || /\s/.test(key)) {
      this.#outcomes.set(conn.id, { isOk: false, text: label.pasteEmpty });
      this.#render();
      return;
    }
    await this.#send(conn, "key", { key });
  }

  /** The ways to a new key on an API-key row: the key page, the board's sign-in (or its approve link), the field, paste. */
  #keyTools(conn: Connection, isBusy: boolean): HTMLElement[] {
    const page = h("a", { attrs: { href: conn.keyPage, rel: "noopener", target: "_blank" }, class: "btn icon-btn gw-page" });
    setIcon(page, "key", label.keyPage(conn.name, conn.keyPage));
    const waiting = this.#signins.get(conn.id);
    const tools: HTMLElement[] = [page];
    if (waiting !== undefined) {
      const approve = h("a", { attrs: { href: waiting.url, rel: "noopener", target: "_blank" }, class: "btn icon-btn gw-approve" });
      setIcon(approve, "login", label.approve(conn.name, waiting.url, waiting.code));
      tools.push(approve);
    } else if (conn.signIn) {
      tools.push(iconButton("login", label.signIn(conn.name), { disabled: isBusy }, () => { void this.#signIn(conn); }, "gw-signin"));
    }
    tools.push(this.#keyForm(conn, isBusy));
    if (canPaste()) tools.push(iconButton("paste", label.paste(conn.name), { disabled: isBusy }, () => { void this.#paste(conn); }, "gw-paste"));
    return tools;
  }

  #keyForm(conn: Connection, isBusy: boolean): HTMLElement {
    const name = label.key(conn.name);
    const attributes = { "aria-label": name, autocomplete: "off", "data-keep": true, disabled: isBusy, name: `key-${conn.id}`, spellcheck: "false", title: name, type: "password" };
    const input = h("input", { attrs: attributes, class: "gw-key" });
    const save = h("button", { attrs: { disabled: isBusy, type: "submit" }, class: "btn icon-btn" });
    setIcon(save, "check", label.save(conn.name));
    const submit = (event: SubmitEvent): void => {
      event.preventDefault();
      const key = input.value.trim();
      input.value = "";
      if (key !== "") void this.#send(conn, "key", { key });
    };
    return h("form", { class: "gw-form", on: { submit } }, input, save);
  }

  #row(conn: Connection, now: number): HTMLElement {
    const isBusy = this.#busy.has(conn.id) || this.#signins.has(conn.id);
    const tested = conn.tested === null ? "" : `, tested ${formatAgo(conn.tested, now)}`;
    const said = `${stateLabel(conn)}${tested}`;
    const outcome = this.#outcomes.get(conn.id);
    const dashboard = h("a", { attrs: { href: this.#dashboard, rel: "noopener", target: "_blank" }, class: "btn icon-btn" });
    setIcon(dashboard, "link", label.dashboard(conn.name));
    return h(
      "li",
      { attrs: { "data-id": conn.id, "data-state": conn.state }, class: "gw-row" },
      h("span", { attrs: { "aria-label": said, role: "img", title: said }, class: "gw-state" }, icon(STATE_ICON[conn.state])),
      h("span", { attrs: { title: conn.provider }, class: "gw-name", text: conn.name }),
      ...(conn.auth === "apikey" ? this.#keyTools(conn, this.#busy.has(conn.id)) : [dashboard]),
      iconButton("retry", label.test(conn.name), { disabled: isBusy }, () => { void this.#send(conn, "test", {}); }, "gw-test"),
      isBusy && h("span", { attrs: { "aria-label": label.loading, role: "progressbar", title: label.loading }, class: "spinner" }),
      outcome !== undefined && h("span", { attrs: { "aria-label": outcome.text, "data-ok": String(outcome.isOk), role: "status", title: outcome.text }, class: "gw-outcome" }, icon(outcome.isOk ? "check" : "failed")),
    );
  }

  #render(): void {
    const kept = snapshotInputs(this.#host);
    const failure = this.#error !== null && h("p", { attrs: { "aria-label": this.#error, role: "alert", title: this.#error }, class: "failure" }, icon("failed"));
    const loading = h("span", { attrs: { "aria-label": label.loading, role: "progressbar", title: label.loading }, class: "spinner" });
    const now = Date.now() / 1000;
    const list = h("ul", { attrs: { "aria-label": label.title }, class: "gw-list" }, ...this.#rows.map((conn) => this.#row(conn, now)));
    this.#host.replaceChildren(...[failure, this.#isLoaded ? list : this.#error === null && loading].filter((part) => part !== false));
    restoreInputs(this.#host, kept);
  }

  disconnectedCallback(): void {
    clearTimeout(this.#timer);
    window.removeEventListener("focus", this.#onFocus);
  }

  connectedCallback(): void {
    window.addEventListener("focus", this.#onFocus);
    const back = h("a", { attrs: { "aria-label": label.back, href: "/", title: label.back }, class: "icon-btn btn back" });
    back.append(icon("back"));
    const reload = iconButton("retry", label.reload, {}, () => { void this.#refresh(); });
    this.replaceChildren(h("header", { class: "head" }, back, h("span", { attrs: { "aria-label": label.title, role: "img", title: label.title }, class: "gw-title" }, icon("gateway")), reload), this.#host);
    this.#render();
    void this.#refresh();
  }
}

export function defineGateway(): void {
  if (customElements.get("gateway-app") === undefined) customElements.define("gateway-app", GatewayApp);
}

/**
 * <gateway-app>: the OmniRoute reconnect panel (T2636). One row per provider connection, failing first. An API-key
 * connection takes a new key (the server then runs the gateway's own test); any row can be tested again; an OAuth
 * login links the OmniRoute dashboard. Loaded once and on the reload button, never polled; a redraw keeps a
 * half-typed key (`data-keep`), and a sent key leaves the page with the request.
 */
import type { Connection } from "@/gateway/schemas";

import { icon, iconButton, setIcon } from "@/components/icons";
import { loadConnections, postConnection, type Verb } from "@/gateway/api";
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

export class GatewayApp extends HTMLElement {
  readonly #busy = new Set<string>();
  #dashboard = "";
  #error: null | string = null;
  readonly #host = h("main", { attrs: { "aria-live": "polite" }, class: "main" });
  #isLoaded = false;
  readonly #outcomes = new Map<string, Outcome>();
  #rows: Connection[] = [];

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
    const isBusy = this.#busy.has(conn.id);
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
      conn.auth === "apikey" ? this.#keyForm(conn, isBusy) : dashboard,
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

  connectedCallback(): void {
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

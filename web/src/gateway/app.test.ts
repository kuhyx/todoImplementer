import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Connection } from "@/gateway/schemas";

import { gatewayList, kilo } from "#fixtures/fixture-gateway";
import { type Handler, stubFetch } from "#fixtures/net";
import { setToken } from "#fixtures/sessions-harness";
import { defineGateway } from "@/gateway/app";

const LIST = "GET /api/gateway/connections";
const KEY = "POST /api/gateway/connections/id-kilo-gateway/key";
const TEST = "POST /api/gateway/connections/id-groq/test";

const q = <T extends Element = HTMLElement>(root: ParentNode, selector: string): T => root.querySelector<T>(selector)!;
const qa = (root: ParentNode, selector: string): HTMLElement[] => [...root.querySelectorAll<HTMLElement>(selector)];
const row = (app: HTMLElement, id: string): HTMLElement => q(app, `li[data-id="${id}"]`);
const fresh = (connection: Connection): object => ({ connection, ok: true });

async function mount(routes: Record<string, unknown> = {}): Promise<{ app: HTMLElement; bodies: (key: string) => unknown[] }> {
  const stub = stubFetch({ [LIST]: gatewayList(), ...routes });
  const app = document.createElement("gateway-app");
  document.body.append(app);
  await vi.waitFor(() => { expect(app.querySelector(".gw-list, .failure")).not.toBeNull(); });
  const bodies = (key: string): unknown[] =>
    stub.calls.filter((call) => `${call.init?.method ?? "GET"} ${call.url}` === key).map((call) => JSON.parse(call.init?.body as string) as unknown);
  return { app, bodies };
}

async function submitKey(app: HTMLElement, value: string): Promise<void> {
  const input = q<HTMLInputElement>(row(app, "id-kilo-gateway"), "input");
  input.value = value;
  q<HTMLFormElement>(row(app, "id-kilo-gateway"), "form").requestSubmit();
  await Promise.resolve();
}

beforeEach(() => {
  defineGateway();
  defineGateway();
  setToken("tok");
});

afterEach(() => {
  document.body.replaceChildren();
  vi.unstubAllGlobals();
});

describe("the connection list", () => {
  it("shows a spinner, then one row per connection in the server's order", async () => {
    stubFetch({ [LIST]: () => new Promise(() => {}) });
    const app = document.createElement("gateway-app");
    document.body.append(app);
    expect(q(app, "main .spinner").getAttribute("role")).toBe("progressbar");
    const { app: loaded } = await mount();
    expect(qa(loaded, "li").map((li) => li.dataset.state)).toEqual(["failing", "off", "cooling", "ok"]);
  });

  it("is text-free: icons named by aria-label and title, the connection names the only text", async () => {
    const { app } = await mount();
    expect(app.textContent).toBe("kilo-gatewayclaudegroqnvidia");
    for (const named of qa(app, "[role=img], button, a")) {
      expect(named.getAttribute("aria-label")).toBe(named.title);
      expect(named.title).not.toBe("");
    }
  });

  it("names the state, the gateway's test status, its error and the last test", async () => {
    vi.spyOn(Date, "now").mockReturnValue(1_793_000_120_000);
    const { app } = await mount();
    expect(q(row(app, "id-kilo-gateway"), ".gw-state").title).toBe("not connected (expired): Token expired, please sign in again, tested 2 min ago");
    expect(q(row(app, "id-claude"), ".gw-state").title).toBe("switched off");
    vi.restoreAllMocks();
  });

  it("takes a key on an API-key row and links the dashboard on an OAuth row", async () => {
    const { app } = await mount();
    const input = q<HTMLInputElement>(row(app, "id-kilo-gateway"), "input");
    expect(input.type).toBe("password");
    expect(input.autocomplete).toBe("off");
    const link = q<HTMLAnchorElement>(row(app, "id-claude"), "a");
    expect(link.href).toBe("http://127.0.0.1:20128/dashboard/providers");
    expect(link.rel).toBe("noopener");
    expect(row(app, "id-claude").querySelector("input")).toBeNull();
  });
});

describe("a new key", () => {
  it("is sent trimmed, leaves the page, and the green row replaces the red one", async () => {
    const { promise, resolve: answer } = Promise.withResolvers<unknown>();
    const pending: Handler = () => promise;
    const { app, bodies } = await mount({ [KEY]: pending });
    await submitKey(app, "  kilo-new-key-42 ");
    expect(bodies(KEY)).toEqual([{ key: "kilo-new-key-42" }]);
    expect(q<HTMLInputElement>(row(app, "id-kilo-gateway"), "input").value).toBe("");
    expect(q<HTMLInputElement>(row(app, "id-kilo-gateway"), "input").disabled).toBe(true);
    expect(row(app, "id-kilo-gateway").querySelector(".spinner")).not.toBeNull();
    answer(fresh(kilo({ error: "", state: "ok", status: "active" })));
    await vi.waitFor(() => { expect(row(app, "id-kilo-gateway").dataset.state).toBe("ok"); });
    const outcome = q(row(app, "id-kilo-gateway"), ".gw-outcome");
    expect(outcome.dataset.ok).toBe("true");
    expect(outcome.title).toBe("connected (active)");
    expect(app.textContent).not.toContain("kilo-new-key-42");
  });

  it("is not sent when blank", async () => {
    const { app, bodies } = await mount();
    await submitKey(app, " ".repeat(3));
    expect(bodies(KEY)).toEqual([]);
  });

  it("that the provider refuses shows a red outcome on a row that stays failing", async () => {
    const { app } = await mount({ [KEY]: fresh(kilo()) });
    await submitKey(app, "stale");
    await vi.waitFor(() => { expect(row(app, "id-kilo-gateway").querySelector(".gw-outcome")).not.toBeNull(); });
    expect(q(row(app, "id-kilo-gateway"), ".gw-outcome").dataset.ok).toBe("false");
  });

  it("that the server refuses shows its message", async () => {
    const refusal = { error: { code: "upstream_unavailable", message: "OmniRoute: cannot reach" }, ok: false };
    const { app } = await mount({ [KEY]: () => Response.json(refusal, { status: 502 }) });
    await submitKey(app, "k");
    await vi.waitFor(() => { expect(q(row(app, "id-kilo-gateway"), ".gw-outcome").title).toBe("OmniRoute: cannot reach"); });
  });

  it("is never sent without the page's CSRF token", async () => {
    const { app, bodies } = await mount();
    setToken(null);
    await submitKey(app, "k");
    expect(bodies(KEY)).toEqual([]);
    expect(q(row(app, "id-kilo-gateway"), ".gw-outcome").title).toContain("CSRF");
  });
});

describe("a retest", () => {
  it("posts an empty body and keeps a key half-typed in another row", async () => {
    const { app, bodies } = await mount({ [TEST]: fresh({ ...gatewayList().connections[2]!, state: "ok" }) });
    q<HTMLInputElement>(row(app, "id-kilo-gateway"), "input").value = "half-typed";
    q<HTMLButtonElement>(row(app, "id-groq"), ".gw-test").click();
    await vi.waitFor(() => { expect(row(app, "id-groq").dataset.state).toBe("ok"); });
    expect(bodies(TEST)).toEqual([{}]);
    expect(q<HTMLInputElement>(row(app, "id-kilo-gateway"), "input").value).toBe("half-typed");
  });
});

describe("a gateway that cannot be read", () => {
  it("shows an alert and the reload button brings the list", async () => {
    stubFetch({});
    const app = document.createElement("gateway-app");
    document.body.append(app);
    await vi.waitFor(() => { expect(app.querySelector(".failure")).not.toBeNull(); });
    expect(app.querySelector(".spinner")).toBeNull();
    expect(q(app, ".failure").title).toContain("HTTP 404");
    stubFetch({ [LIST]: gatewayList() });
    q<HTMLButtonElement>(app, "header button").click();
    await vi.waitFor(() => { expect(app.querySelector(".failure")).toBeNull(); });
    expect(qa(app, "li")).toHaveLength(4);
  });

  it("keeps the last list beside the alert when a reload fails", async () => {
    const { app } = await mount();
    stubFetch({});
    q<HTMLButtonElement>(app, "header button").click();
    await vi.waitFor(() => { expect(app.querySelector(".failure")).not.toBeNull(); });
    expect(qa(app, "li")).toHaveLength(4);
  });
});

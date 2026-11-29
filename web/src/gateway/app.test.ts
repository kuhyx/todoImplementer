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

describe("getting a key (T2639)", () => {
  const SIGNIN = "POST /api/gateway/connections/id-kilo-gateway/signin";
  const CHECK = "POST /api/gateway/connections/id-kilo-gateway/check";
  const APPROVE = "https://app.kilo.ai/device-auth?code=AB12-CD34";
  const waiting = { code: "AB12-CD34", connection: null, expires: 1_793_000_600, message: "", state: "waiting", url: APPROVE };
  const answer = (signin: object): object => ({ ok: true, signin });

  function fakeTab(): { close: ReturnType<typeof vi.fn>; location: { href: string }; opener: unknown } {
    const tab = { close: vi.fn(), location: { href: "" }, opener: globalThis as unknown };
    vi.spyOn(globalThis, "open").mockReturnValue(tab as unknown as Window);
    return tab;
  }

  function clipboard(readText: () => Promise<string>): void {
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { readText } });
  }

  afterEach(() => {
    vi.restoreAllMocks();
    Reflect.deleteProperty(navigator, "clipboard");
  });

  it("links the page where each provider makes its keys, and says the steps", async () => {
    const { app } = await mount();
    const page = q<HTMLAnchorElement>(row(app, "id-kilo-gateway"), "a.gw-page");
    expect(page.href).toBe("https://app.kilo.ai/profile");
    expect(page.target).toBe("_blank");
    expect(page.title).toContain("opens app.kilo.ai");
    expect(page.title).toContain("create an API key");
    expect(q<HTMLAnchorElement>(row(app, "id-groq"), "a.gw-page").href).toBe("https://console.groq.com/keys");
    expect(row(app, "id-claude").querySelector(".gw-page")).toBeNull();
    expect(qa(app, ".gw-signin").map((button) => button.closest("li")?.dataset.id)).toEqual(["id-kilo-gateway"]);
  });

  it("signs kilo-gateway in: opens the approve page, waits, then shows the saved key's green row", async () => {
    const { promise, resolve: approve } = Promise.withResolvers<unknown>();
    const checks: Handler[] = [() => answer(waiting), () => promise];
    let checkIndex = 0;
    const tab = fakeTab();
    const { app, bodies } = await mount({ [CHECK]: (_init: RequestInit | undefined, _url: string) => checks[checkIndex++]!(_init, _url), [SIGNIN]: answer(waiting) });
    q<HTMLButtonElement>(row(app, "id-kilo-gateway"), ".gw-signin").click();
    await vi.waitFor(() => { expect(tab.location.href).toBe(APPROVE); });
    expect(tab.opener).toBeNull();
    expect(bodies(SIGNIN)).toEqual([{ back: location.origin }]);
    const link = q<HTMLAnchorElement>(row(app, "id-kilo-gateway"), "a.gw-approve");
    expect(link.href).toBe(APPROVE);
    expect(link.title).toContain("code AB12-CD34");
    expect(row(app, "id-kilo-gateway").querySelector(".gw-signin")).toBeNull();
    expect(row(app, "id-kilo-gateway").querySelector(".spinner")).not.toBeNull();
    globalThis.dispatchEvent(new Event("focus"));
    await vi.waitFor(() => { expect(bodies(CHECK)).toHaveLength(1); });
    await vi.waitFor(() => { // a focus during a check is dropped: that check schedules the next one itself
      globalThis.dispatchEvent(new Event("focus"));
      expect(bodies(CHECK)).toHaveLength(2);
    });
    approve(answer({ ...waiting, code: "", connection: kilo({ error: "", state: "ok", status: "active" }), expires: null, state: "done", url: "" }));
    await vi.waitFor(() => { expect(row(app, "id-kilo-gateway").dataset.state).toBe("ok"); });
    expect(q(row(app, "id-kilo-gateway"), ".gw-outcome").dataset.ok).toBe("true");
    expect(row(app, "id-kilo-gateway").querySelector(".gw-approve")).toBeNull();
    expect(row(app, "id-kilo-gateway").querySelector(".spinner")).toBeNull();
  });

  it("ends a denied sign-in with the server's reason and offers it again", async () => {
    fakeTab();
    const denied = answer({ ...waiting, code: "", expires: null, message: "the sign-in was denied", state: "denied", url: "" });
    const { app } = await mount({ [CHECK]: denied, [SIGNIN]: answer(waiting) });
    q<HTMLButtonElement>(row(app, "id-kilo-gateway"), ".gw-signin").click();
    await vi.waitFor(() => { expect(row(app, "id-kilo-gateway").querySelector(".gw-approve")).not.toBeNull(); });
    globalThis.dispatchEvent(new Event("focus"));
    await vi.waitFor(() => { expect(q(row(app, "id-kilo-gateway"), ".gw-outcome").title).toBe("the sign-in was denied"); });
    expect(row(app, "id-kilo-gateway").querySelector(".gw-signin")).not.toBeNull();
  });

  it("closes the blank tab when the sign-in cannot start", async () => {
    const tab = fakeTab();
    const refusal = { error: { code: "bad_request", message: "the provider did not start a sign-in (HTTP 500)" }, ok: false };
    const { app } = await mount({ [SIGNIN]: () => Response.json(refusal, { status: 400 }) });
    q<HTMLButtonElement>(row(app, "id-kilo-gateway"), ".gw-signin").click();
    await vi.waitFor(() => { expect(q(row(app, "id-kilo-gateway"), ".gw-outcome").title).toContain("HTTP 500"); });
    expect(tab.close).toHaveBeenCalledOnce();
  });

  it("pastes the copied key in one press, trimmed", async () => {
    clipboard(() => Promise.resolve("  kilo-new-key-42\n"));
    const { app, bodies } = await mount({ [KEY]: fresh(kilo({ error: "", state: "ok", status: "active" })) });
    q<HTMLButtonElement>(row(app, "id-kilo-gateway"), ".gw-paste").click();
    await vi.waitFor(() => { expect(row(app, "id-kilo-gateway").dataset.state).toBe("ok"); });
    expect(bodies(KEY)).toEqual([{ key: "kilo-new-key-42" }]);
  });

  it.each([
    ["holds no key", () => Promise.resolve("two words"), "holds no key"],
    ["cannot be read", () => Promise.reject(new Error("denied")), "did not let this page read"],
  ])("sends nothing when the clipboard %s", async (_case, read, said) => {
    clipboard(read);
    const { app, bodies } = await mount();
    q<HTMLButtonElement>(row(app, "id-kilo-gateway"), ".gw-paste").click();
    await vi.waitFor(() => { expect(q(row(app, "id-kilo-gateway"), ".gw-outcome").title).toContain(said); });
    expect(bodies(KEY)).toEqual([]);
  });

  it("has no paste button where the browser has no clipboard", async () => {
    const { app } = await mount();
    expect(app.querySelector(".gw-paste")).toBeNull();
  });
});

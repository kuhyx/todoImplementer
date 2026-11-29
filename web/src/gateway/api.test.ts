import { afterEach, describe, expect, it, vi } from "vitest";

import { gatewayList, kilo } from "#fixtures/fixture-gateway";
import { stubFetch } from "#fixtures/net";
import { loadConnections, postConnection, postSignin, postUrl } from "@/gateway/api";
import { ApiError } from "@/lib/http";

afterEach(() => { vi.unstubAllGlobals(); });

const URL = "/api/gateway/connections/id-kilo-gateway/key";
const post = (): Promise<unknown> => postConnection("id-kilo-gateway", "key", { key: "k" }, "tok");

describe("loadConnections", () => {
  it("parses the list", async () => {
    stubFetch({ "GET /api/gateway/connections": gatewayList() });
    const list = await loadConnections();
    expect(list.connections).toHaveLength(4);
  });
});

describe("postConnection", () => {
  it("sends the body with the CSRF header and resolves with the fresh row", async () => {
    const stub = stubFetch({ [`POST ${URL}`]: { connection: kilo({ state: "ok" }), ok: true } });
    expect(await post()).toMatchObject({ id: "id-kilo-gateway", state: "ok" });
    expect(stub.calls[0]?.init?.headers).toEqual({ "Content-Type": "application/json", "X-Todoimpl-Token": "tok" });
    expect(JSON.parse(stub.calls[0]?.init?.body as string)).toEqual({ key: "k" });
    expect(postUrl("a b", "test")).toBe("/api/gateway/connections/a%20b/test");
  });

  it("rejects with the server's own message and code", async () => {
    const refusal = { error: { code: "upstream_unavailable", message: "OmniRoute: cannot reach" }, ok: false };
    stubFetch({ [`POST ${URL}`]: () => Response.json(refusal, { status: 502 }) });
    await expect(post()).rejects.toMatchObject({ code: "upstream_unavailable", message: "OmniRoute: cannot reach", status: 502 });
  });

  it("names the status when the refusal has no error shape", async () => {
    stubFetch({ [`POST ${URL}`]: () => Response.json({ nope: 1 }, { status: 500 }) });
    await expect(post()).rejects.toMatchObject({ code: "http", message: `${URL}: HTTP 500` });
  });

  it("rejects a 200 whose shape the contract does not allow", async () => {
    stubFetch({ [`POST ${URL}`]: { connection: { ...kilo(), apiKey: "x" }, ok: true } });
    await expect(post()).rejects.toBeInstanceOf(ApiError);
    await expect(post()).rejects.toThrow(/unexpected shape/v);
  });
});

describe("postSignin", () => {
  const waiting = { code: "", connection: null, expires: 1, message: "", state: "waiting", url: "https://openrouter.ai/auth?x=1" };

  it("starts with this page's origin, where OpenRouter's sign-in comes back to (T2640), and checks with {}", async () => {
    const base = "POST /api/gateway/connections/id-openrouter";
    const stub = stubFetch({ [`${base}/check`]: { ok: true, signin: waiting }, [`${base}/signin`]: { ok: true, signin: waiting } });
    expect(await postSignin("id-openrouter", "signin", "tok")).toMatchObject({ state: "waiting" });
    await postSignin("id-openrouter", "check", "tok");
    expect(stub.calls.map((call) => JSON.parse(call.init?.body as string) as unknown)).toEqual([{ back: location.origin }, {}]);
  });
});

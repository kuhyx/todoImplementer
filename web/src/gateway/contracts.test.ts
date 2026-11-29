/** The JSON Schema and the Zod mirror agree on the shared fixture and on the bodies the page sends. */
import { describe, expect, it } from "vitest";

import { contractValidator } from "#fixtures/contract-ajv";
import { gatewayList, kilo } from "#fixtures/fixture-gateway";
import { connectionList, result, signinResult } from "@/gateway/schemas";

describe("contracts/gateway.schema.json", () => {
  it("accepts the shared fixture and a result in both validators", () => {
    expect(contractValidator("gateway")(gatewayList())).toBe(true);
    expect(connectionList.safeParse(gatewayList()).success).toBe(true);
    const fresh = { connection: kilo({ state: "ok" }), ok: true };
    expect(contractValidator("gateway", "result")(fresh)).toBe(true);
    expect(result.safeParse(fresh).success).toBe(true);
  });

  it("accepts a waiting and a finished sign-in in both validators (T2639)", () => {
    const waiting = { ok: true, signin: { code: "AB12", connection: null, expires: 1, message: "", state: "waiting", url: "https://app.kilo.ai/device-auth?code=AB12" } };
    const done = { ok: true, signin: { ...waiting.signin, code: "", connection: kilo({ state: "ok" }), expires: null, state: "done", url: "" } };
    for (const body of [waiting, done]) {
      expect(contractValidator("gateway", "signin_result")(body)).toBe(true);
      expect(signinResult.safeParse(body).success).toBe(true);
    }
    const leaky = { ok: true, signin: { ...waiting.signin, token: "secret" } };
    expect(contractValidator("gateway", "signin_result")(leaky)).toBe(false);
    expect(signinResult.safeParse(leaky).success).toBe(false);
  });

  it("rejects a row that carries a key in both validators", () => {
    const bad = { ...gatewayList(), connections: [{ ...kilo(), apiKey: "ab12****" }] };
    expect(contractValidator("gateway")(bad)).toBe(false);
    expect(connectionList.safeParse(bad).success).toBe(false);
  });

  it.each([
    ["key_body", { key: "kilo-new-key-42" }, true],
    ["key_body", { key: "two words" }, false],
    ["key_body", { key: "" }, false],
    ["key_body", {}, false],
    ["test_body", {}, true],
    ["test_body", { key: "x" }, false],
  ])("%s %j is %s", (def, body, valid) => {
    expect(contractValidator("gateway", def)(body)).toBe(valid);
  });
});

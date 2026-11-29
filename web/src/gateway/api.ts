/** The panel's requests: GET the connections, POST a new key, a retest or a sign-in step; a refusal rejects with the server's own message. */
import type { z } from "zod";

import { type Connection, type ConnectionList, connectionList, failure, result, type Signin, signinResult } from "@/gateway/schemas";
import { ApiError, getJson, readJson, send, shapeMessage } from "@/lib/http";

export const LIST_URL = "/api/gateway/connections";
export type Verb = "key" | "test";
export type SigninVerb = "check" | "signin";
export const postUrl = (id: string, verb: SigninVerb | Verb): string => `${LIST_URL}/${encodeURIComponent(id)}/${verb}`;

export const loadConnections = (): Promise<ConnectionList> => getJson(LIST_URL, connectionList);

/** POST `{key}` (verb key) or `{}` (verb test) with the page's CSRF token; resolves with the fresh row. */
export async function postConnection(id: string, verb: Verb, body: Record<string, string>, csrf: string): Promise<Connection> {
  const response = await postJson(postUrl(id, verb), body, csrf, result);
  return response.connection;
}

/**
 * Start a sign-in (signin: POST `{back}`, this page's origin, where OpenRouter's PKCE login comes back to, T2640)
 * or ask about it once (check: POST `{}`); resolves with its state (T2639).
 */
export async function postSignin(id: string, verb: SigninVerb, csrf: string): Promise<Signin> {
  const body = verb === "signin" ? { back: location.origin } : {};
  const response = await postJson(postUrl(id, verb), body, csrf, signinResult);
  return response.signin;
}

async function postJson<T extends z.ZodType>(url: string, body: Record<string, string>, csrf: string, schema: T): Promise<z.infer<T>> {
  const response = await send(url, {
    body: JSON.stringify(body),
    headers: { "Content-Type": "application/json", "X-Todoimpl-Token": csrf },
    method: "POST",
  });
  const payload = await readJson(url, response);
  if (!response.ok) {
    const refused = failure.safeParse(payload);
    const message = refused.success ? refused.data.error.message : `${url}: HTTP ${String(response.status)}`;
    throw new ApiError(message, { code: refused.success ? refused.data.error.code : "http", status: response.status });
  }
  const parsed = schema.safeParse(payload);
  if (!parsed.success) throw new ApiError(shapeMessage(url, parsed.error), { code: "shape", status: response.status });
  return parsed.data;
}

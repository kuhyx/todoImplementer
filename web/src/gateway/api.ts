/** The panel's requests: GET the connections, POST a new key or a retest; a refusal rejects with the server's own message. */
import { type Connection, type ConnectionList, connectionList, failure, result } from "@/gateway/schemas";
import { ApiError, getJson, readJson, send, shapeMessage } from "@/lib/http";

export const LIST_URL = "/api/gateway/connections";
export type Verb = "key" | "test";
export const postUrl = (id: string, verb: Verb): string => `${LIST_URL}/${encodeURIComponent(id)}/${verb}`;

export const loadConnections = (): Promise<ConnectionList> => getJson(LIST_URL, connectionList);

/** POST `{key}` (verb key) or `{}` (verb test) with the page's CSRF token; resolves with the fresh row. */
export async function postConnection(id: string, verb: Verb, body: Record<string, string>, csrf: string): Promise<Connection> {
  const url = postUrl(id, verb);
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
  const parsed = result.safeParse(payload);
  if (!parsed.success) throw new ApiError(shapeMessage(url, parsed.error), { code: "shape", status: response.status });
  return parsed.data.connection;
}

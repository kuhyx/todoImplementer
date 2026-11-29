/** The shared /api/gateway/connections payload (tests/fixtures/gateway.json): failing, off, cooling, ok; API key and OAuth. */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import type { Connection, ConnectionList } from "@/gateway/schemas";

export const gatewayList = (): ConnectionList =>
  JSON.parse(readFileSync(join(import.meta.dirname, "..", "..", "..", "tests", "fixtures", "gateway.json"), "utf8")) as ConnectionList;

export function kilo(patch: Partial<Connection> = {}): Connection {
  return { ...gatewayList().connections[0]!, ...patch };
}

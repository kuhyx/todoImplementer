/** Accessible names only: the panel shows icons, names and ages; these words live in `title` and `aria-label` (textgate). */
import type { IconName } from "@/components/icons";
import type { Connection } from "@/gateway/schemas";

export const STATE_ICON: Record<Connection["state"], IconName> = { cooling: "cooling", failing: "failed", off: "offline", ok: "check" };
const STATE_LABEL: Record<Connection["state"], string> = { cooling: "cooling down", failing: "not connected", off: "switched off", ok: "connected" };

/** The state icon's name: the state, the gateway's own test status and its last error. */
export function stateLabel(conn: Connection): string {
  const status = conn.status === "" ? "" : ` (${conn.status})`;
  const error = conn.error === "" ? "" : `: ${conn.error}`;
  return `${STATE_LABEL[conn.state]}${status}${error}`;
}

export const label = {
  back: "todoImplementer",
  dashboard: (name: string): string => `Reconnect ${name} in the OmniRoute dashboard (OAuth login)`,
  key: (name: string): string => `New API key for ${name}`,
  loading: "Loading the gateway's connections",
  noToken: "This page has no CSRF token: reload it",
  reload: "Reload the connections",
  save: (name: string): string => `Save the key and test ${name}`,
  test: (name: string): string => `Test ${name} again`,
  title: "OmniRoute connections",
};

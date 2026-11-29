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

function host(url: string): string {
  try {
    const u = new URL(url);
    return u.host;
  } catch {
    return url;
  }
}

export const label = {
  /** T2639: a sign-in waiting for kuhy's approval on the provider's page. */
  approve: (name: string, url: string, code: string): string => {
    const hostString = host(url);
    const codeString = code === "" ? "" : ` (code ${code})`;
    return `Waiting for you to approve ${name} on ${hostString}${codeString}: open it again here if that tab closed; the board saves the key once you approve`;
  },
  back: "todoImplementer",
  dashboard: (name: string): string => `Reconnect ${name} in the OmniRoute dashboard (OAuth login)`,
  key: (name: string): string => `New API key for ${name}`,
  /** T2639: where the provider makes keys, and the steps after it. */
  keyPage: (name: string, url: string): string =>
    `Get a ${name} key: opens ${host(url)}. Sign in there, create an API key, copy it, come back and press paste`,
  loading: "Loading the gateway's connections",
  noToken: "This page has no CSRF token: reload it",
  paste: (name: string): string => `Paste the copied key and save it for ${name}`,
  pasteDenied: "The browser did not let this page read the clipboard: paste the key into the field instead",
  pasteEmpty: "The clipboard holds no key: copy it on the provider's page first (one line, no spaces)",
  reload: "Reload the connections",
  save: (name: string): string => `Save the key and test ${name}`,
  signIn: (name: string): string => `Sign ${name} in from here: opens its approve page in a new tab, and the board saves the key once you approve`,
  signInLost: "The sign-in could not be checked: press sign in again",
  test: (name: string): string => `Test ${name} again`,
  title: "OmniRoute connections",
};

import type { SessionCard } from "@/lib/schemas";

/** One of kuhy's own Claude Code sessions on the board: where it runs, what it last said (DOCS-term.md, His own sessions). */
import { icon } from "@/components/icons";
import { h } from "@/lib/dom";
import { formatAgo } from "@/lib/format";

export const KIND_LABEL: Record<SessionCard["kind"], string> = { done: "Done", finished: "Says done", needs: "Needs you", working: "Working" };
const KIND_TONE: Record<SessionCard["kind"], string> = { done: "muted", finished: "ok", needs: "warn", working: "accent" };

/** "Terminator", "tmux" (the board's own) or "not running": where the session's claude is now. */
export function whereLine(session: SessionCard): string {
  return session.terminal ?? "not running";
}

export function renderSessionCard(session: SessionCard, now: number): HTMLButtonElement {
  const label = "Terminal session";
  return h(
    "button",
    { attrs: { "data-kind": session.kind, "data-session": session.id, type: "button" }, class: "card session-card" },
    h(
      "span",
      { class: "card-top" },
      h("span", { attrs: { "data-tone": KIND_TONE[session.kind] }, class: "chip", text: KIND_LABEL[session.kind] }),
      h("span", { attrs: { "aria-label": label, role: "img", title: label }, class: "tier-badge" }, icon("terminal")),
    ),
    h("span", { class: "card-title", text: session.title }),
    session.current !== "" && h("span", { class: "card-current", text: session.current }),
    h("span", { class: "card-meta", text: [session.project, whereLine(session), formatAgo(session.updated, now)].join(" · ") }),
  );
}

/** The sessions of one column, above its cards. */
export function sessionGroup(sessions: SessionCard[], now: number, onSession: (id: string) => void): false | HTMLElement {
  if (sessions.length === 0) return false;
  return h(
    "section",
    { attrs: { "aria-label": "Your sessions" }, class: "group" },
    h("h3", { class: "group-head" }, h("span", { class: "group-name", text: "Your sessions" }), h("span", { class: "count", text: String(sessions.length) })),
    ...sessions.map((session) => {
      const button = renderSessionCard(session, now);
      button.addEventListener("click", () => {
        onSession(session.id);
      });
      return button;
    }),
  );
}

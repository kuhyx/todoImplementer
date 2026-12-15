import type { Status, TaskCard } from "@/lib/schemas-common";

/** One board card. Every word comes from the server's card; the status label is display text for the enum only. */
import { icon } from "@/components/icons";
import { h } from "@/lib/dom";
import { formatAgo } from "@/lib/format";

export const STATUS_LABEL: Record<Status, string> = {
  backlog: "Backlog",
  cancelled: "Abandoned",
  done: "Done",
  done_manually: "Done manually",
  finished: "Says done",
  needs_you: "Needs you",
  paused_limit: "Paused: plan limit",
  queued: "Queued",
  shipping: "Shipping",
  waiting_phone_update: "Waiting for phone",
  working: "Working",
  yours: "Yours",
};

export const STATUS_TONE: Record<Status, "accent" | "muted" | "ok" | "warn"> = {
  backlog: "muted",
  cancelled: "muted",
  done: "muted",
  done_manually: "muted",
  finished: "ok",
  needs_you: "warn",
  paused_limit: "warn",
  queued: "muted",
  shipping: "accent",
  waiting_phone_update: "accent",
  working: "accent",
  yours: "muted",
};

export function statusChip(status: Status): HTMLElement {
  return h("span", { attrs: { "data-tone": STATUS_TONE[status] }, class: "chip", text: STATUS_LABEL[status] });
}

/**
 * One board card, drawn as a session card is (components/session-card.ts; kuhy, 2026-12-14: "I want ALL of the
 * tasks to ALWAYS use the same format"): status chip and terminal icon, title, what it last said, repo and age.
 */
export function renderCard(card: TaskCard, now: number): HTMLButtonElement {
  const label = "Terminal session";
  return h(
    "button",
    { attrs: { "data-id": card.id, "data-status": card.status, type: "button" }, class: "card session-card" },
    h(
      "span",
      { class: "card-top" },
      statusChip(card.status),
      h("span", { attrs: { "aria-label": label, role: "img", title: label }, class: "tier-badge" }, icon("terminal")),
    ),
    h("span", { class: "card-title", text: card.title }),
    card.current !== "" && h("span", { class: "card-current", text: card.current }),
    h("span", { class: "card-meta", text: [card.repo ?? "no repo", formatAgo(card.updated, now)].join(" · ") }),
  );
}

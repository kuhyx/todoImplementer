/** The keyboard trap of a modal drawer (the task drawer, New task), and the task drawer's small helpers. */
import type { Action } from "@/lib/schemas-common";

import { h } from "@/lib/dom";

/** A button of a server action: disabled with its reason. */
export function withReason(button: HTMLButtonElement, action: Action): HTMLButtonElement {
  button.disabled = !action.enabled;
  if (action.reason !== null) button.title = action.reason;
  button.dataset.action = action.id;
  return button;
}

/** The model name a meta line shows: the picker's label for the card's model. */
export function modelLabel(action: Action | undefined): null | string {
  if (action?.value === undefined) return null;
  return action.choices?.find((choice) => choice.id === action.value)?.label ?? action.value;
}

const FOCUSABLE = 'button:not([aria-disabled="true"]), textarea, input, select, summary, [href]';

/** Keep Tab inside the dialog (aria-modal). */
export function trapTab(event: KeyboardEvent, root: HTMLElement): void {
  const items = [...root.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((item) => !item.closest("[hidden]"));
  const index = items.findIndex((item) => item.matches(":focus"));
  if (index === 0 && event.shiftKey) {
    event.preventDefault();
    items.at(-1)?.focus();
  } else if (index === items.length - 1 && !event.shiftKey) {
    event.preventDefault();
    items[0]?.focus();
  }
}

/**
 * The model or priority of a card: a select of the server's choices, `post`ed on change; no visible label, the line
 * is short. `effort` (the model's, from kuhy's Claude Code settings) shows after it (kuhy, 2026-12-16).
 */
export function picker(action: Action, post: (value: string) => void, effort: null | string = null): HTMLElement {
  const select = h(
    "select",
    { attrs: { "aria-label": action.label, "data-action": action.id, disabled: !action.enabled, title: action.reason ?? action.label }, on: { change: () => { post(select.value); } } },
    ...(action.choices ?? []).map((choice) => h("option", { attrs: { selected: choice.id === action.value, value: choice.id }, text: choice.note === undefined ? choice.label : `${choice.label} (${choice.note})` })),
  );
  const note = effort === null ? null : h("span", { attrs: { title: "Effort (Claude Code settings)" }, class: "drawer-effort", text: `${effort} effort` });
  return h("label", { class: "drawer-picker" }, select, note);
}

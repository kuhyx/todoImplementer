/** The keyboard trap of a modal drawer (the task drawer, New task), and the task drawer's small helpers. */
import type { Action } from "@/lib/schemas-common";

import { iconButton, setIcon } from "@/components/icons";
import { h } from "@/lib/dom";

/**
 * A button of a server action: disabled with its reason. It stays clickable (aria-disabled, dashed look) so a click
 * can say why instead of doing nothing (kuhy, 2026-12-20, af6bcade-0: "I click start but nothing happens ... no
 * error is shown"); the drawer's click paths refuse a disabled action with its reason.
 */
export function withReason(button: HTMLButtonElement, action: Action): HTMLButtonElement {
  button.setAttribute("aria-disabled", String(!action.enabled));
  button.classList.toggle("is-disabled", !action.enabled);
  if (action.reason !== null) button.title = action.reason;
  button.dataset.action = action.id;
  return button;
}

/** Cancel and Won't do: a trash icon, armed by the first click (`armed`: the next click confirms). */
export function trashButton(action: Action, armed: boolean, activate: () => void): HTMLButtonElement {
  const button = iconButton("trash", action.label, {}, activate);
  if (armed) {
    button.dataset.armed = "true";
    setIcon(button, "trash", `${action.label}: click again to confirm`);
  }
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

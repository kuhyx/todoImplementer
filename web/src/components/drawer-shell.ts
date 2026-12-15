/** The keyboard trap of a modal drawer (the task drawer, New task), and the task drawer's small helpers. */
import type { Action } from "@/lib/schemas-common";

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

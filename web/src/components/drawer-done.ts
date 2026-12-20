/**
 * The Done when input of a card drawer (kuhy, 2026-12-15, 56478566-0: "if the card is missing something it should
 * show me the input for this something first"). The server offers the `done-when` action only while Start is
 * refused for a note with no done line; Save adds `Done: <text>` to the note and Start then goes.
 */
import type { Action } from "@/lib/schemas-common";

import { h } from "@/lib/dom";

export function doneField(action: Action, save: (text: string) => void): HTMLElement {
  const input = h("textarea", { attrs: { "aria-label": action.label, name: "done-when", placeholder: "e.g. the page shows the new menu", rows: 2 }, class: "send-box" });
  const submit = (): void => {
    const text = input.value.trim();
    if (text === "") {
      input.focus();
      return;
    }
    save(text);
  };
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) submit();
  });
  const button = h("button", { attrs: { "data-action": action.id, type: "button" }, class: "btn", on: { click: submit }, text: "Save" });
  const why = "Start needs a done line: how will you tell this is done?";
  return h("div", { attrs: { "data-slot": "done-when" }, class: "done-when" }, h("p", { class: "done-when-why", text: why }), input, h("div", { class: "send-row" }, button));
}

/** A refused Start goes to the input it waits for (kuhy, 2026-12-20: "did NOT inform me ... did not just give me the input"). */
export function focusDone(field: HTMLElement | null): void {
  const input = field?.querySelector("textarea");
  if (input === null || input === undefined) return;
  input.scrollIntoView({ block: "nearest" });
  input.focus();
}

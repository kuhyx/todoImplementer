/**
 * The bottom of a card or session drawer (kuhy, 2026-12-16: the top bar hidden, "all actions ... moved to one line"
 * at the bottom with the title, status and repo; the rest "in some extended details"; Send "in bottom right" as an
 * arrow; the message box one line long that grows as he writes). Shared by components/drawer.ts and
 * components/session-drawer.ts, so both keep one format.
 */
import { iconButton } from "@/components/icons";
import { h } from "@/lib/dom";

/** The message box: one line, taller with each line written, up to its CSS max-height (then it scrolls). */
export function messageBox(name: null | string): HTMLTextAreaElement {
  const box = h("textarea", { attrs: { "aria-label": "Message to Claude", name, placeholder: "Message to Claude", rows: 1 }, class: "send-box" });
  box.addEventListener("input", () => { fitBox(box); });
  return box;
}

/** Fit the box's height to its text; call it after setting the value from code (a sent message clears it). */
export function fitBox(box: HTMLTextAreaElement): void {
  box.style.height = "auto";
  if (box.value !== "") box.style.height = `${String(box.scrollHeight + box.offsetHeight - box.clientHeight)}px`;
}

/** The arrow that sends, at the bottom right. */
export function sendArrow(click: () => void): HTMLButtonElement {
  return iconButton("send", "Send", { "data-send": true }, click, "send-arrow");
}

/**
 * The details toggle and its panel: the panel opens above the bottom line and stays as he left it across
 * repaints. `fill` puts the details in it; the toggle is drawn only while there are some.
 */
export class DetailsPanel {
  #isOpen = false;
  readonly panel = h("div", { attrs: { "data-slot": "more", hidden: true, id: "drawer-more" }, class: "drawer-more" });

  reset(): void {
    this.#isOpen = false;
    this.panel.hidden = true;
    this.panel.replaceChildren();
  }

  /** Put `children` in the panel and answer its toggle, or null when there is nothing to show. */
  fill(children: readonly (HTMLElement | null)[]): HTMLButtonElement | null {
    const shown = children.filter((child): child is HTMLElement => child !== null);
    const same = this.panel.children.length === shown.length && shown.every((child, index) => this.panel.children[index] === child);
    if (!same) this.panel.replaceChildren(...shown);
    this.panel.hidden = !this.#isOpen || shown.length === 0;
    if (shown.length === 0) return null;
    const label = this.#isOpen ? "Hide details" : "Details";
    const toggle = iconButton("info", label, { "aria-controls": "drawer-more", "aria-expanded": String(this.#isOpen), "data-details": true }, () => {
      this.#isOpen = !this.#isOpen;
      this.panel.hidden = !this.#isOpen;
      toggle.setAttribute("aria-expanded", String(this.#isOpen));
      toggle.setAttribute("aria-label", this.#isOpen ? "Hide details" : "Details");
      toggle.title = toggle.getAttribute("aria-label") ?? "";
    });
    return toggle;
  }
}

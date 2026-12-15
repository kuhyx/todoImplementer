import type { RepoPart, TaskCard } from "@/lib/schemas-common";

/**
 * A repo card's parts in its drawer, each with a pen to edit its own title and text before the run reaches it
 * (856c0f0a; the 2026-12-14 one-format drawer had dropped it, kuhy, 2026-12-15: "fix it"). The server decides
 * which parts are editable (`parts[].edit`); a locked pen carries its reason in aria-label and title. The draft
 * outlives a repaint of the drawer, the form locks while the server writes, a loader names a wait over 1 s, and
 * the server's answer is the truth. Icons only: titles and text are kuhy's own content.
 */
import { loader, showToast } from "@/components/feedback";
import { iconButton } from "@/components/icons";
import { renderParts } from "@/components/repo-parts";
import { csrfToken } from "@/lib/boot";
import { h } from "@/lib/dom";
import { errorText } from "@/lib/http";
import { postPartEdit } from "@/lib/part-edit-api";

const SLOW_MS = 1000;

interface Draft {
  body: string;
  title: string;
}

export class PartsPanel {
  #card: null | TaskCard = null;
  #draft: Draft = { body: "", title: "" };
  readonly #done: () => Promise<void>;
  #open: null | string = null;
  #pending = false;
  readonly #root = h("div", { attrs: { "data-slot": "parts" } });
  #slow = false;

  /** `done` re-reads the task once a save landed. */
  constructor(done: () => Promise<void>) {
    this.#done = done;
  }

  /** The parts block of `card` (empty for a card with no parts); the same element every call. */
  render(card: TaskCard): HTMLElement {
    this.#card = card;
    this.#paint();
    return this.#root;
  }

  reset(): void {
    this.#card = null;
    this.#open = null;
    this.#pending = false;
    this.#slow = false;
    this.#root.replaceChildren();
  }

  #paint(): void {
    const parts = this.#card?.parts ?? [];
    if (parts.length === 0) {
      this.#root.replaceChildren();
      return;
    }
    const block = renderParts(parts);
    for (const part of parts) {
      const row = block.querySelector<HTMLElement>(`li[data-id="${CSS.escape(part.id)}"]`);
      if (row === null) continue;
      const shown = row.querySelector(".p-title");
      if (this.#pending && this.#open === part.id && shown !== null) shown.textContent = this.#draft.title.trim(); // at once
      row.append(this.#pen(part));
      if (this.#open === part.id && part.edit.enabled) row.append(this.#form(part));
    }
    this.#root.replaceChildren(block);
  }

  #pen(part: RepoPart): HTMLElement {
    const label = part.edit.enabled ? `Edit ${part.title}` : `Edit ${part.title}: ${part.edit.reason ?? ""}`;
    const button = iconButton("edit", label, { "data-part-edit": part.id, disabled: !part.edit.enabled || this.#pending }, () => {
      this.#open = part.id;
      this.#draft = { body: part.body ?? "", title: part.title_source ?? part.title };
      this.#paint();
      this.#root.querySelector<HTMLInputElement>(`[name="part-title-${part.id}"]`)?.focus();
    });
    button.title = part.edit.enabled ? "Edit" : (part.edit.reason ?? "");
    return h("span", { attrs: { "data-part-tools": "" }, class: "p-tools" }, button);
  }

  #form(part: RepoPart): HTMLElement {
    const keep = (key: keyof Draft) => (event: Event): void => {
      this.#draft = { ...this.#draft, [key]: (event.target as HTMLInputElement | HTMLTextAreaElement).value };
    };
    const isLocked = this.#pending;
    const title = h("input", { attrs: { "aria-label": "Title", disabled: isLocked, maxlength: 200, name: `part-title-${part.id}`, type: "text", value: this.#draft.title }, class: "p-input", on: { input: keep("title") } });
    const body = h("textarea", { attrs: { "aria-label": "Text", disabled: isLocked, name: `part-body-${part.id}`, rows: 6 }, class: "p-input", on: { input: keep("body") } });
    body.value = this.#draft.body;
    const save = iconButton("check", "Save", { "aria-busy": isLocked, "data-part-save": part.id, disabled: isLocked }, () => void this.#save(part, title, body));
    const cancel = iconButton("close", "Cancel", { "data-part-cancel": part.id, disabled: isLocked }, () => {
      this.#open = null;
      this.#paint();
    });
    const wait = isLocked && this.#slow && loader(`Saving part ${part.id} to its todo note…`);
    return h("div", { attrs: { "data-part-form": part.id, role: "group" }, class: "p-form" }, title, body, h("span", { class: "p-form-actions" }, save, cancel), wait);
  }

  async #save(part: RepoPart, titleBox: HTMLInputElement, bodyBox: HTMLTextAreaElement): Promise<void> {
    const csrf = csrfToken();
    const card = this.#card;
    const title = titleBox.value.trim();
    if (title === "") {
      titleBox.setAttribute("aria-invalid", "true");
      titleBox.focus();
      return;
    }
    if (csrf === null || card === null) {
      showToast("This page has no CSRF token (index.html was not stamped by the server). Reload it from the server.", "error");
      return;
    }
    this.#draft = { body: bodyBox.value, title: titleBox.value };
    this.#pending = true;
    this.#paint();
    const timer = setTimeout(() => {
      this.#slow = true;
      this.#paint();
    }, SLOW_MS);
    try {
      await postPartEdit(card.id, part.id, title, bodyBox.value, csrf);
      this.#open = null;
      this.#pending = false;
      await this.#done();
      this.#root.dispatchEvent(new CustomEvent("task-changed", { bubbles: true }));
    } catch (error) {
      showToast(errorText(error), "error");
    } finally {
      clearTimeout(timer);
      this.#pending = false;
      this.#slow = false;
      this.#paint();
    }
  }
}

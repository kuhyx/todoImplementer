/**
 * The Send to Claude box and its attachments (T2320): a paste, a drop or the picker adds any file (kuhy, 2026-12-22:
 * "attach anything not only images"). A png/jpeg/webp/gif (10 MB) is a #N thumbnail and `[Image #N]` at the caret;
 * any other file (100 MB) is a #N chip with its name and `[File #N]`; a refused file toasts why. Send uploads each
 * one once (POST /api/upload) and the send POST carries `images: [{upload}]`; a removed chip drops its tag and
 * renumbers the rest. The chips stay until a send succeeds, so a retry uploads nothing twice.
 */
import { showToast } from "@/components/feedback";
import { icon, iconButton } from "@/components/icons";
import { h } from "@/lib/dom";
import { dropTag, IMAGE_TYPES, insertTag, sendProblem } from "@/lib/image-tags";
import { uploadFile } from "@/lib/newtask-api";

interface Item {
  file: File;
  id?: string;
  url?: string; // an image's thumbnail; a file shows its name
}

export class SendImages {
  readonly #list = h("ul", { attrs: { "aria-label": "Attachments" }, class: "send-images nt-thumbs" });
  #items: Item[] = [];
  readonly box: HTMLTextAreaElement;
  readonly nodes: HTMLElement[];

  constructor() {
    this.box = h("textarea", {
      attrs: { "aria-label": "Message to Claude", "data-keep": true, name: "send", placeholder: "Send to Claude: a note, an answer or a correction", rows: 2 },
      on: {
        paste: (event) => {
          const files = [...(event.clipboardData?.files ?? [])];
          if (files.length === 0) return;
          event.preventDefault();
          this.add(files);
        },
      },
    });
    const input = h("input", { attrs: { hidden: true, multiple: true, name: "send-images", type: "file" } });
    input.addEventListener("change", () => {
      this.add([...(input.files ?? [])]);
      input.value = "";
    });
    const pick = iconButton("attach", "Attach images or files (or paste them)", { "data-send-images": "pick" }, () => { input.click(); });
    this.nodes = [pick, input, this.#list];
  }

  #remove(index: number): void {
    for (const { url } of this.#items.splice(index, 1)) if (url !== undefined) URL.revokeObjectURL(url);
    this.box.value = dropTag(this.box.value, index + 1);
    this.#paint();
  }

  #paint(): void {
    this.#list.replaceChildren(
      ...this.#items.map(({ file, url }, index) => {
        return h(
          "li",
          {},
          url === undefined
            ? h("span", { attrs: { title: file.name }, class: "nt-file" }, icon("file"), h("span", { text: file.name }))
            : h("img", { attrs: { alt: file.name, src: url, title: file.name } }),
          h("span", { class: "chip-n", text: `#${String(index + 1)}` }),
          iconButton("trash", `Remove ${url === undefined ? "file" : "image"} #${String(index + 1)}`, { "data-send-images": "remove" }, () => { this.#remove(index); }),
        );
      }),
    );
  }

  add(files: readonly File[]): void {
    for (const file of files) {
      const why = sendProblem(file, this.#items.length);
      if (why === null) {
        const isImage = IMAGE_TYPES.includes(file.type);
        this.#items.push(isImage ? { file, url: URL.createObjectURL(file) } : { file });
        insertTag(this.box, this.#items.length, isImage ? "Image" : "File");
      } else showToast(why, "error");
    }
    this.#paint();
  }

  /** How many images and files are attached (the N of `[Image #N]` / `[File #N]`). */
  get count(): number {
    return this.#items.length;
  }

  /** Uploads what is not uploaded yet; answers the refs in chip order. */
  async upload(csrf: string): Promise<{ upload: string }[]> {
    for (const item of this.#items) item.id ??= await uploadFile(item.file, csrf);
    return this.#items.map(({ id = "" }) => ({ upload: id }));
  }

  /** After a successful send: no chips, no object URLs. */
  clear(): void {
    for (const { url } of this.#items) if (url !== undefined) URL.revokeObjectURL(url);
    this.#items = [];
    this.#paint();
  }
}

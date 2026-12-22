/**
 * Numbered attachments for Send to Claude and New task (contracts/requests.schema.json `image_ref`): which files are
 * images, and the `[Image #N]` / `[File #N]` tags. Send takes any file (kuhy, 2026-12-22: "attach anything not only
 * images ... files, pdfs, documents, binaries whatever"); images and files share one numbering.
 */
export const IMAGE_TYPES: readonly string[] = ["image/png", "image/jpeg", "image/webp", "image/gif"];
const MB = 1024 * 1024;
export const MAX_IMAGE = 10 * MB;
export const MAX_SEND_FILE = 100 * MB; // server uploads.MAX_FILE
export const MAX_IMAGES = 1000; // no real cap: the bytes are capped (T2426)
const TAG = /\[(Image|File) #(\d+)\]( ?)/gv;
export type TagKind = "File" | "Image";

/** Why `file` cannot be image number `count + 1`, or null when it can. */
export function imageProblem(file: File, count: number): null | string {
  if (!IMAGE_TYPES.includes(file.type)) return `${file.name}: not a PNG, JPEG, WebP or GIF image`;
  if (file.size > MAX_IMAGE) return `${file.name}: over ${String(MAX_IMAGE / MB)} MB`;
  return count >= MAX_IMAGES ? `${file.name}: at most ${String(MAX_IMAGES)} images per message` : null;
}

/** Why `file` cannot be attachment number `count + 1` of a send (any file: images to 10 MB, others to 100 MB), or null. */
export function sendProblem(file: File, count: number): null | string {
  if (IMAGE_TYPES.includes(file.type)) return imageProblem(file, count);
  if (file.size > MAX_SEND_FILE) return `${file.name}: over ${String(MAX_SEND_FILE / MB)} MB`;
  return count >= MAX_IMAGES ? `${file.name}: at most ${String(MAX_IMAGES)} files per message` : null;
}

/** Put `[Image #n]` (or `[File #n]`) at the caret, with a space on each side unless one is already there. */
export function insertTag(box: HTMLTextAreaElement, n: number, kind: TagKind = "Image"): void {
  const { selectionEnd: end, selectionStart: start, value } = box;
  const lead = start === 0 || /\s/v.test(value.charAt(start - 1)) ? "" : " ";
  const trail = /\s/v.test(value.charAt(end)) ? "" : " ";
  box.setRangeText(`${lead}[${kind} #${String(n)}]${trail}`, start, end, "end");
}

/** Drop the tag of attachment `n` (and the space after it) and move every later tag, image or file, down by one. */
export function dropTag(text: string, n: number): string {
  return text.replaceAll(TAG, (_whole: string, kind: string, digits: string, space: string) => {
    const at = Number(digits);
    if (at === n) return "";
    return `[${kind} #${String(at > n ? at - 1 : at)}]${space}`;
  });
}

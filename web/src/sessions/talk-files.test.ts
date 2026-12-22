/** Send to Claude takes any file, not only images (kuhy, 2026-12-22: "attach anything not only images ... files, pdfs, documents, binaries whatever"). */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { result, sid, transcriptPage } from "#fixtures/fixture-sessions";
import { image, pdf, sized } from "#fixtures/newtask";
import { click, flush, install, mount, q, uninstall } from "#fixtures/sessions-harness";
import { dropTag, MAX_SEND_FILE, sendProblem } from "@/lib/image-tags";

beforeEach(() => {
  install();
  let made = 0;
  URL.createObjectURL = vi.fn(() => `blob:${String(++made)}`);
  URL.revokeObjectURL = vi.fn();
});
afterEach(uninstall);

const TX1 = `GET /api/sessions/${sid(1)}/transcript`;
const ids = ["e", "f"].map((c) => c.repeat(32));

describe("Send to Claude with files", () => {
  it("numbers an image and a PDF together, shows the PDF by name, and uploads both as {upload} refs", async () => {
    let next = 0;
    const harness = await mount("", {
      routes: {
        "POST /api/sessions/send": () => result({ session: sid(1) }),
        "POST /api/upload": () => ({ ok: true, upload: { id: ids[next++], name: "x", size: 2 } }),
        [TX1]: () => transcriptPage(1),
      },
    });
    await click(q(harness.app, `tr[data-id="${sid(1)}"] .title-btn`));
    const detail = q(harness.app, `tr[data-id="${sid(1)}"] + .detail-row`);
    const input = q<HTMLInputElement>(detail, "input[type=file]");
    expect(input.hasAttribute("accept")).toBe(false);
    Object.defineProperty(input, "files", { configurable: true, value: [image("red.png"), pdf("Report.pdf")] });
    input.dispatchEvent(new Event("change", { bubbles: true }));
    await flush();
    const box = q<HTMLTextAreaElement>(detail, "textarea");
    expect(box.value).toBe("[Image #1] [File #2] ");
    expect(q(detail, ".send-images .nt-file").textContent).toBe("Report.pdf");
    expect(detail.querySelectorAll(".send-images img")).toHaveLength(1);
    await click(q(detail, '[data-compose="send"]'));
    const posts = harness.stub.calls.filter((call) => call.init?.method === "POST");
    expect(posts.map((post) => post.url)).toEqual(["/api/upload", "/api/upload", "/api/sessions/send"]);
    expect(JSON.parse(posts[2]?.init?.body as string)).toMatchObject({ images: ids.map((upload) => ({ upload })) });
  });
});

describe("the tags", () => {
  it("drops a file's tag and moves later images and files down", () => {
    expect(dropTag("[Image #1] [File #2] [Image #3] [File #4]", 2)).toBe("[Image #1] [Image #2] [File #3]");
  });

  it("takes any file up to the file cap, an image up to its own", () => {
    expect(sendProblem(pdf("tool", "application/octet-stream"), 0)).toBeNull();
    expect(sendProblem(sized("big.zip", MAX_SEND_FILE + 1), 0)).toContain("over 100 MB");
    expect(sendProblem(new File(["px"], "a.png", { type: "image/png" }), 0)).toBeNull();
  });
});

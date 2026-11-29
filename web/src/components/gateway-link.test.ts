import { describe, expect, it } from "vitest";

import { renderUsage } from "@/components/usage-strip";
import { makeUsage } from "@/test/fixture-detail";
import { NOW } from "@/test/fixtures";

const linkOf = (strip: HTMLElement): HTMLAnchorElement => strip.querySelector<HTMLAnchorElement>("a.gateway-link")!;

describe("the OmniRoute link on the board (T2636)", () => {
  it("is an icon link after the sessions link, named only by aria-label and title", () => {
    const link = linkOf(renderUsage(null, null, null, null, NOW));
    expect(link.getAttribute("href")).toBe("/gateway");
    expect(link.textContent).toBe("");
    expect(link.querySelector("svg")).not.toBeNull();
    expect(link.getAttribute("aria-label")).toBe(link.title);
    expect(link.dataset.tone).toBeUndefined();
    expect(link.previousElementSibling?.classList.contains("sessions-link")).toBe(true);
  });

  it("turns amber and counts the failing providers while one is out", () => {
    const link = linkOf(renderUsage(makeUsage(), null, null, null, NOW));
    expect(link.dataset.tone).toBe("warn");
    expect(link.title).toContain("2 failing");
  });

  it("stays plain when every provider is up", () => {
    const usage = makeUsage();
    if (usage.free !== undefined) usage.free.counts.failing = 0;
    expect(linkOf(renderUsage(usage, null, null, null, NOW)).dataset.tone).toBeUndefined();
  });
});

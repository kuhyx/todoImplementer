import { describe, expect, it } from "vitest";

import { statusChip } from "@/components/card";

describe("done manually", () => {
  it("[T2064] the status chip tells it from a shipped card", () => {
    expect(statusChip("done_manually").textContent).toBe("Done manually");
    expect(statusChip("done").textContent).toBe("Done");
  });
});

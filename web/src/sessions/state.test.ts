/** The outside-the-session state: the server's words drawn as icons and counts, the list as text, the shape checked once. */
import { describe, expect, it } from "vitest";

import { contractValidator } from "#fixtures/contract-ajv";
import { stateCell, stateDetails, stateList, toMap } from "@/sessions/state";

const ID = "11111111-2222-4333-8444-555555555555";
const SHA = "a".repeat(40);
const payload = {
  probes: 2,
  read_bytes: 10,
  scan_ms: 3.5,
  state: {
    [ID]: {
      ci: [{ branch: "main", repo: "kuhyx/demo", runs: [{ conclusion: "failure", name: "ci", status: "completed", url: "https://github.com/kuhyx/demo/actions/runs/1" }], sha: SHA, state: "failure" as const }],
      ci_state: "failure" as const,
      error_count: 2,
      errors: [
        { kind: "billing" as const, text: "Credit balance is too low", tool: "Bash", ts: "2026-12-01T08:00:08.000Z" },
        { kind: "archived" as const, text: "remote: This repository was archived so it is read-only.", tool: "Bash", ts: "2026-12-01T08:00:12.000Z" },
      ],
      jobs: [{ command: "make test", id: "bjob1", state: "running" as const, ts: "2026-12-01T08:00:02.000Z" }],
      running: 2,
      units: [{ name: "claude-job-1.service", state: "running" as const }],
    },
  },
};

describe("session state", () => {
  it("is the shape the contract names, in both validators", () => {
    expect(contractValidator("sessions", "state")(payload)).toBe(true);
    expect(stateList.safeParse(payload).success).toBe(true);
    const bad = { ...payload, probes: -1 };
    expect(contractValidator("sessions", "state")(bad)).toBe(false);
    expect(stateList.safeParse(bad).success).toBe(false);
  });

  it("draws the cell as icons and counts with the words in title", () => {
    const entry = toMap(stateList.parse(payload)).get(ID);
    const cell = stateCell(entry);
    const badges = [...cell.querySelectorAll<HTMLElement>(".state-badge")];
    expect(badges.map((badge) => badge.dataset.state)).toEqual(["running", "failure", "errors"]);
    expect(badges[0]?.textContent).toBe("2");
    expect(badges[2]?.textContent).toBe("2");
    expect(cell.textContent).toBe("22");
    expect(badges[1]?.title).toBe("CI failed");
  });

  it("is empty when the server said nothing about a session", () => {
    expect(stateCell(undefined).children).toHaveLength(0);
    expect(stateDetails(undefined)).toEqual([]);
  });

  it("lists the job, the unit, the run's conclusion and each error's own text, kind first", () => {
    const lines = stateDetails(toMap(stateList.parse(payload)).get(ID));
    expect(lines).toHaveLength(5);
    expect(lines[0]?.textContent).toContain("make test");
    expect(lines[0]?.querySelector("[data-state]")?.getAttribute("title")).toBe("running");
    expect(lines[1]?.textContent).toContain("claude-job-1.service");
    expect(lines[2]?.querySelector("a")?.title).toBe("ci: failure");
    expect(lines[3]?.firstElementChild?.getAttribute("title")).toBe("billing error");
    expect(lines[3]?.textContent).toBe("Credit balance is too low");
    expect(lines[4]?.firstElementChild?.getAttribute("title")).toBe("archived repository");
  });
});

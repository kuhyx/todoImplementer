import { describe, expect, it } from "vitest";

import { autoLine, renderCard } from "@/components/card";
import { renderHead } from "@/components/drawer-sections";
import { taskCard } from "@/lib/schemas-common";
import { makeDetail } from "@/test/fixture-detail";
import { preset } from "@/test/fixture-presets";
import { makeCards, NOW } from "@/test/fixtures";

const base = makeCards()[0]!;

describe("the card's auto note", () => {
  it("[T2557] names the reset watch's token optimization run on the card and in the drawer", () => {
    const tokenopt = { ...base, ...preset("working", true), auto: "tokenopt" };
    expect(taskCard.parse(tokenopt)).toEqual(tokenopt);
    expect(renderCard(tokenopt, NOW).querySelector(".card-auto")?.textContent).toBe("auto: token optimization after reset");
    expect(renderHead(makeDetail(tokenopt)).querySelector(".drawer-auto")?.textContent).toBe("auto: token optimization after reset");
    expect(autoLine(base)).toBeNull();
    expect(renderCard(base, NOW).querySelector(".card-auto")).toBeNull();
  });
});

import { describe, expect, it } from "vitest";
import { readoutDates } from "./netWorth";

const nb = (xs: string[]) => xs.map((x) => x.replace(/ /g, "\u00a0"));

describe("readoutDates", () => {
  it("always says the year when read out, and drops it from the tag when the line stays in this year", () => {
    expect(readoutDates(["2026-08-30", "2026-09-30"], "2026-12-17")).toEqual({
      points: nb(["Aug 30, 2026", "Sep 30, 2026"]), tags: nb(["Aug 30", "Sep 30"]),
    });
  });
  it("keeps the year in the tag when the line crosses years", () => {
    expect(readoutDates(["2025-12-17", "2026-12-17"], "2026-12-17").tags).toEqual(nb(["Dec 17, 2025", "Dec 17, 2026"]));
  });
});

import { describe, expect, it } from "vitest";
import type { ForecastEvent } from "$lib/types";
import { addDays, goesOut, monthEnd, monthWeeks, outCents } from "./calendar";

const ev = (amount: number, kind = "recurring", extra: Partial<ForecastEvent> = {}): ForecastEvent => ({ date: "2026-06-20", name: "X", amount, kind, ...extra });

describe("the month calendar's days", () => {
  it("lays a month out Monday to Sunday, with blanks before the 1st and after the last day", () => {
    const june = monthWeeks("2026-06");   // June 1, 2026 is a Monday
    expect(june[0][0]).toBe("2026-06-01");
    expect(june.at(-1)!.filter(Boolean).at(-1)).toBe("2026-06-30");
    expect(june.every((w) => w.length === 7)).toBe(true);
    const march = monthWeeks("2026-03");   // March 1, 2026 is a Sunday
    expect(march[0]).toEqual([null, null, null, null, null, null, "2026-03-01"]);
    expect(march.flat().filter(Boolean)).toHaveLength(31);
  });

  it("counts days by the calendar, across months and years", () => {
    expect(addDays("2026-06-17", 30)).toBe("2026-07-17");
    expect(addDays("2026-12-20", 30)).toBe("2027-01-19");
    expect(addDays("2026-03-07", 2)).toBe("2026-03-09");   // across the change to daylight saving time
    expect(monthEnd("2026-02")).toBe("2026-02-28");
    expect(monthEnd("2028-02")).toBe("2028-02-29");
    expect(monthEnd("2026-12")).toBe("2026-12-31");
  });
});

describe("what the month takes out", () => {
  it("adds what goes out of cash, in whole cents, and leaves money in, skipped dates and annual fees out", () => {
    const list = [ev(-0.1), ev(-0.2), ev(-2140), ev(3150), ev(0, "recurring", { overridden: true, original_amount: -45 }), ev(-325, "fee"), ev(-723.76, "card")];
    expect(outCents(list)).toBe(10 + 20 + 214000 + 72376);   // 0.1 + 0.2 is 0.30000000000000004 in floating point; cents are exact
    expect(list.filter(goesOut).map((e) => e.amount)).toEqual([-0.1, -0.2, -2140, -723.76]);
    expect(outCents([])).toBe(0);
  });
});

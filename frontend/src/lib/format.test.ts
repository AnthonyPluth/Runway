import { afterEach, describe, expect, it, vi } from "vitest";
import { barWidth, fmt, fmt0, fmt0Down, fmtSigned, fmtSigned0, daysBetween, fmtDate, fmtDateTime, fmtDow, isoDay, monthLabel, monthShort, nb, parseDate, pct, pctSigned, plural, relDay, relTime, serverTime, shortMoney, thisMonth } from "./format";

const NBSP = " ";

afterEach(() => { vi.useRealTimers(); });

describe("money", () => {
  it("formats dollars and cents", () => {
    expect(fmt(1234.5)).toBe("$1,234.50");
    expect(fmt(-5)).toBe("-$5.00");
    expect(fmt(null)).toBe("$0.00");
    expect(fmt(undefined)).toBe("$0.00");
  });
  it("formats whole dollars", () => {
    expect(fmt0(1234.5)).toBe("$1,235");
    expect(fmt0(null)).toBe("$0");
  });
  it("rounds a low down, so a balance said to stay above it really does, and gives a negative low to the cent", () => {
    expect(fmt0Down(4820.55)).toBe("$4,820");
    expect(fmt0Down(-12.2)).toBe("-$12.20");
    expect(fmt0Down(1000)).toBe("$1,000");
    expect(fmt0Down(null)).toBe("$0");
  });
  it("signs an amount with a plus for money in and a real minus for money out", () => {
    expect(fmtSigned(1234.56)).toBe("+$1,234.56");
    expect(fmtSigned(-1234.56)).toBe("−$1,234.56");
    expect(fmtSigned(0)).toBe("$0.00");
    expect(fmtSigned(-0.004)).toBe("$0.00");
    expect(fmtSigned(0.005)).toBe("+$0.01");
    expect(fmtSigned(null)).toBe("$0.00");
    expect(fmtSigned0(1234.5)).toBe("+$1,235");
    expect(fmtSigned0(-40.2)).toBe("−$40");
    expect(fmtSigned0(-0.4)).toBe("$0");
    expect(fmtSigned0(undefined)).toBe("$0");
  });
  it("shortens amounts for chart axes", () => {
    expect(shortMoney(0)).toBe("$0");
    expect(shortMoney(350)).toBe("$350");
    expect(shortMoney(-350)).toBe("−$350");
    expect(shortMoney(1000)).toBe("$1k");
    expect(shortMoney(1200)).toBe("$1.2k");
    expect(shortMoney(12_345)).toBe("$12k");
    expect(shortMoney(1_500_000)).toBe("$1.5M");
    expect(shortMoney(-2_000_000)).toBe("−$2M");
  });
});

describe("dates", () => {
  it("reads a day as local midnight, ignoring any time", () => {
    const d = parseDate("2026-09-28T23:30:00Z");
    expect([d.getFullYear(), d.getMonth(), d.getDate(), d.getHours()]).toEqual([2026, 8, 28, 0]);
  });
  it("writes a local day back out", () => {
    expect(isoDay(new Date(2026, 0, 5, 23, 59))).toBe("2026-01-05");
    expect(isoDay(parseDate("2026-12-31"))).toBe("2026-12-31");
  });
  it("keeps dates on one line", () => {
    expect(fmtDate("2026-10-30")).toBe(`Oct${NBSP}30`);
    expect(fmtDow("2026-10-30")).toBe(`Fri,${NBSP}Oct${NBSP}30`);
    expect(fmtDate("2026-10-30", { month: "short", day: "numeric", year: "numeric" })).toBe(`Oct${NBSP}30,${NBSP}2026`);
    expect(nb("in 3 days")).toBe(`in${NBSP}3${NBSP}days`);
  });
  it("says how far off a day is", () => {
    const today = "2026-09-28";
    expect(relDay("2026-09-28", today)).toBe("today");
    expect(relDay("2026-09-29", today)).toBe("tomorrow");
    expect(relDay("2026-10-01", today)).toBe("Thursday");
    expect(relDay("2026-10-04", today)).toBe("Sunday");
    expect(relDay("2026-10-05", today)).toBe(`Oct${NBSP}5`);
    expect(relDay("2026-09-27", today)).toBe(`Sep${NBSP}27`);
  });
  it("counts days across a month end", () => {
    expect(relDay("2026-03-01", "2026-02-28")).toBe("tomorrow");
  });
});

describe("daysBetween", () => {
  it("counts whole days, signed", () => {
    expect(daysBetween("2026-09-28", "2026-09-28")).toBe(0);
    expect(daysBetween("2026-09-28", "2026-10-01")).toBe(3);
    expect(daysBetween("2026-10-01", "2026-09-28")).toBe(-3);
    expect(daysBetween("2026-12-31", "2027-01-01")).toBe(1);
  });
  it("ignores a time after the date", () => {
    expect(daysBetween("2026-09-28T23:30:00Z", "2026-09-30")).toBe(2);
  });
  it("stays whole across daylight-saving changes", () => {
    // 2026: US clocks go forward on Mar 8 and back on Nov 1, so those days are 23 and 25 hours long
    // (a no-op in a zone without them, which still passes).
    expect(daysBetween("2026-03-07", "2026-03-09")).toBe(2);
    expect(daysBetween("2026-03-08", "2026-03-09")).toBe(1);
    expect(daysBetween("2026-10-31", "2026-11-02")).toBe(2);
    expect(daysBetween("2026-11-01", "2026-11-02")).toBe(1);
    expect(daysBetween("2026-11-02", "2026-03-07")).toBe(-240);
  });
});

describe("months", () => {
  it("names a month", () => {
    expect(monthLabel("2026-09")).toBe("September 2026");
    expect(monthLabel("2027-01")).toBe("January 2027");
    expect(monthShort("2026-09")).toBe("Sep");
    expect(monthShort("2026-09", true)).toBe("Sep 2026");
  });
  it("knows this month", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(2026, 8, 15, 12));
    expect(thisMonth()).toBe("2026-09");
  });
});

describe("serverTime", () => {
  it("reads an offset, a local ISO time, and the log's UTC form", () => {
    expect(serverTime("2026-09-30T12:02:00+00:00").toISOString()).toBe("2026-09-30T12:02:00.000Z");
    expect(serverTime("2026-09-30T07:02:00-05:00").toISOString()).toBe("2026-09-30T12:02:00.000Z");
    expect(serverTime("2026-09-30 12:02:00").toISOString()).toBe("2026-09-30T12:02:00.000Z");
    expect(serverTime("2026-09-30T08:02:00").toISOString()).toBe("2026-09-30T12:02:00.000Z");
  });
});

describe("relTime", () => {
  it("reads server timestamps as UTC", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-09-28T18:00:00Z"));
    expect(relTime("2026-09-28 17:59:00")).toBe("just now");
    expect(relTime("2026-09-28 17:30:00")).toBe("30 minutes ago");
    expect(relTime("2026-09-28 15:00:00")).toBe("3 hours ago");
    expect(relTime("2026-09-28T15:00:00Z")).toBe("3 hours ago");
    expect(relTime("2026-09-20 12:00:00")).toBe(`Sep${NBSP}20,${NBSP}2026`);
  });
  it("is blank with no timestamp", () => {
    expect(relTime(null)).toBe("");
    expect(relTime("")).toBe("");
  });
});

describe("plural", () => {
  it("adds an s except for one", () => {
    expect(plural(1, "item")).toBe("1 item");
    expect(plural(0, "item")).toBe("0 items");
    expect(plural(3, "item")).toBe("3 items");
  });
});

describe("pctSigned", () => {
  it("signs a change with a plus or a real minus, and none when it rounds to nothing", () => {
    expect(pctSigned(0.12)).toBe("+12%");
    expect(pctSigned(-0.871)).toBe("−87%");
    expect(pctSigned(0)).toBe("0%");
    expect(pctSigned(-0.004)).toBe("0%");
    expect(pctSigned(1.5)).toBe("+150%");
  });
});

describe("pct", () => {
  it("formats a share as a percentage", () => {
    expect(pct(0)).toBe("0%");
    expect(pct(0.001)).toBe("<1%");
    expect(pct(-0.1234)).toBe("−12%");
    expect(pct(-0.001)).toBe("−<1%");
    expect(pct(0.004)).toBe("<1%");
    expect(pct(0.005)).toBe("1%");
    expect(pct(0.1)).toBe("10%");
    expect(pct(0.5)).toBe("50%");
    expect(pct(0.994)).toBe("99%");
    expect(pct(0.995)).toBe(">99%");
    expect(pct(0.999)).toBe(">99%");
    expect(pct(1)).toBe("100%");
  });
});

describe("barWidth", () => {
  it("turns a share into a width clamped to 0–100% and rounded to a tenth", () => {
    expect(barWidth(0)).toBe("0%");
    expect(barWidth(1 / 3)).toBe("33.3%");
    expect(barWidth(1)).toBe("100%");
    expect(barWidth(1.5)).toBe("100%");
    expect(barWidth(-1)).toBe("0%");
    expect(barWidth(Infinity)).toBe("100%");
  });
  it("is an empty bar with no share", () => {
    expect(barWidth(NaN)).toBe("0%");
    expect(barWidth(null)).toBe("0%");
    expect(barWidth(undefined)).toBe("0%");
  });
});

describe("fmtDateTime", () => {
  it("shows the day and time in the local zone", () => {
    expect(fmtDateTime(new Date("2026-09-28T21:54:00Z"))).toBe("Sep 28, 5:54 PM");
  });
});

import { describe, expect, it } from "vitest";
import type { ForecastEvent } from "$lib/types";
import { comingUp, lowestEvent } from "./comingUp";

const ev = (date: string, name: string, amount: number, kind = "recurring"): ForecastEvent => ({ date, name, amount, kind });

describe("comingUp", () => {
  it("puts annual fees among the events, by date and then amount", () => {
    const events = [ev("2026-10-01", "Rent", -1500), ev("2026-10-15", "Pay", 3000)];
    const fees = [ev("2026-10-10", "Sapphire annual fee", -95, "fee"), ev("2026-10-01", "Gold annual fee", -325, "fee")];
    expect(comingUp({ events, fees }).map((e) => e.name)).toEqual(["Rent", "Gold annual fee", "Sapphire annual fee", "Pay"]);
  });

  it("adds the recurring charges on cards when asked (Transactions), not otherwise (Overview)", () => {
    const events = [ev("2026-10-01", "Rent", -1500)];
    const charges = [{ ...ev("2026-10-01", "Streaming", -15), account_id: "card", account: "Travel Card" }, ev("2026-09-30", "Music", -11)];
    expect(comingUp({ events, charges }).map((e) => e.name)).toEqual(["Rent"]);
    const all = comingUp({ events, charges }, { charges: true });
    expect(all.map((e) => e.name)).toEqual(["Music", "Rent", "Streaming"]);
    expect(all[2]).toMatchObject({ account_id: "card", account: "Travel Card" });
    expect(comingUp({ events }, { charges: true }).map((e) => e.name)).toEqual(["Rent"]);
  });

  it("works without fees (an older server)", () => {
    expect(comingUp({ events: [ev("2026-10-01", "Rent", -1500)] }).map((e) => e.name)).toEqual(["Rent"]);
  });
});

// Recurring's Next 30 days and its calendar cut this list at a day; the Dashboard's call is the list as it was.
describe("comingUp, cut at a day", () => {
  const before = (fc: { events: ForecastEvent[]; fees?: ForecastEvent[]; charges?: ForecastEvent[] }, charges = false) =>
    [...fc.events, ...(fc.fees ?? []), ...(charges ? fc.charges ?? [] : [])].sort((a, b) => a.date.localeCompare(b.date) || a.amount - b.amount);
  const fc = {
    events: [ev("2026-07-20", "Rent", -1500), ev("2026-06-17", "Electric", -118), ev("2026-06-18", "Pay", 3150), ev("2026-06-17", "Gym", -45)],
    fees: [ev("2026-07-17", "Gold annual fee", -325, "fee")],
    charges: [ev("2026-06-20", "Streaming", -15)],
  };

  it("gives the Dashboard exactly the list it had before `until` existed", () => {
    expect(JSON.stringify(comingUp(fc))).toBe(JSON.stringify(before(fc)));
    expect(JSON.stringify(comingUp(fc, { charges: true }))).toBe(JSON.stringify(before(fc, true)));
    expect(comingUp(fc, { until: undefined })).toEqual(comingUp(fc));
  });

  it("keeps what comes on or before the day, in the same order, and nothing after it", () => {
    expect(comingUp(fc, { until: "2026-07-17" }).map((e) => e.name)).toEqual(["Electric", "Gym", "Pay", "Gold annual fee"]);
    expect(comingUp(fc, { until: "2026-07-17" })).toEqual(comingUp(fc).slice(0, 4));
    expect(comingUp(fc, { until: "2026-06-16" })).toEqual([]);
  });

  it("names the biggest payment on the lowest day, as Coming up marks it", () => {
    expect(lowestEvent({ ...fc, low: { date: "2026-06-17", balance: 10 } })?.name).toBe("Electric");
    expect(lowestEvent({ ...fc, low: null })).toBeNull();
    expect(lowestEvent({ ...fc, low: { date: "2026-06-18", balance: 10 } })).toBeNull();   // only money in that day
  });
});

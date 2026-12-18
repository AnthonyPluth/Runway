import { describe, expect, it } from "vitest";
import type { AppState, Missed, Overview } from "$lib/types";
import { attentionCount, attentionRows, countLabel, listed, SHOWN, type AttentionRow } from "./attention";

const TODAY = "2026-06-17";
const NOW = new Date("2026-06-17T10:00:00");
const fc = (extra: Partial<Overview> = {}): Overview => ({
  today: TODAY, dates: [TODAY], total: [1000], low: null,
  accounts: [{ id: "chk", name: "Everyday Checking", kind: "checking", balance: 1000 }],
  events: [], cards: [], warnings: [], warning_links: [], missed: [], ...extra,
});
const DONE = { bank: true, primary: true, recurring: true, budgets: true, dismissed: true };
const state = (extra: Partial<AppState> = {}): AppState => ({ connected: true, last_sync_ok: "2026-06-17T07:00:00", setup: DONE, ...extra });
const missed = (id: number, name: string, date: string): Missed => ({ key: `rec:${id}:${date}`, recurring_id: id, name, amount: -50, date });
const pick = (rows: AttentionRow[]) => rows.map((r) => [r.section, r.title, r.sub]);

const VISA_LATE = {
  text: "Rewards Visa: $120.00 was due Jun 10 and no payment has shown up yet.", href: "#accounts/connections", setting: false,
  group: "cards" as const, subject: "Rewards Visa", short: "$120.00 was due Jun 10 · no payment yet", forecast: true,
  headline: "Rewards Visa’s $120.00 payment isn’t in the forecast", why: "It was due Jun 10 and hasn’t shown up",
};
const BIG = {
  text: "2 payments over $1,000 in the last 90 days aren’t in the forecast (Roofing Co); add them as recurring items.",
  href: "#recurring", setting: true, group: "recurring" as const, subject: "2 payments over $1,000",
  short: "Not in the forecast · add as recurring", forecast: false,
};

describe("attentionRows", () => {
  it("has nothing to say when all is well", () => {
    const rows = attentionRows(fc(), state(), [], NOW);
    expect(rows).toEqual([]);
    expect(attentionCount(rows)).toBe(0);
  });

  it("asks for a forecast account when there is none, which can't be put away", () => {
    const [row] = attentionRows(fc({ accounts: [] }), state(), [], NOW);
    expect(row).toMatchObject({ section: "Forecast", title: "No account to forecast yet", sub: "Choose your forecast account",
      href: "#dashboard?forecast", forecast: true, dismiss: null, held: false });
  });

  it("says the last sync failed, with its message, put away by that message", () => {
    const [row] = attentionRows(fc(), state({ last_log: { ok: false, message: "The bridge didn’t answer" } }), [], NOW);
    expect(row).toMatchObject({ section: "Connections", title: "Last sync failed", sub: "The bridge didn’t answer",
      href: "#accounts/connections", dismiss: "The bridge didn’t answer" });
  });

  it("says the bank data is out of date past the header pill's limit, as the pill does", () => {
    expect(attentionRows(fc(), state({ last_sync_ok: "2026-06-16T09:00:00" }), [], NOW)).toEqual([]);
    const [row] = attentionRows(fc(), state({ last_sync_ok: "2026-06-14T07:00:00" }), [], NOW);
    expect(row).toMatchObject({ section: "Connections", title: "Bank data is out of date", sub: "Updated 3 days ago",
      href: "#accounts/connections", dismiss: "Updated 3 days ago" });
  });

  it("splits a bank's message into the bank and what it said, and keeps one without a bank whole", () => {
    const rows = attentionRows(fc(), state({ sync_warnings: ["Sample Bank: the login expired", "Reauthentication is needed"] }), [], NOW);
    expect(pick(rows)).toEqual([
      ["Connections", "Sample Bank", "the login expired"],
      ["Connections", "A bank connection", "Reauthentication is needed"],
    ]);
    expect(rows.map((r) => r.dismiss)).toEqual(["Sample Bank: the login expired", "Reauthentication is needed"]);
  });

  it("keys a long message by its first 400 characters, the most the server keeps", () => {
    const long = `Sample Bank: ${"x".repeat(500)}`;
    const [row] = attentionRows(fc(), state({ sync_warnings: [long] }), [long.slice(0, 400)], NOW);
    expect(row.dismiss).toBe(long.slice(0, 400));
    expect(row.held).toBe(true);
  });

  it("lists each forecast warning by its subject and short reason, under its group, put away by its message", () => {
    const rows = attentionRows(fc({ warning_links: [BIG, VISA_LATE] }), state(), [], NOW);
    expect(pick(rows)).toEqual([
      ["Cards", "Rewards Visa", "$120.00 was due Jun 10 · no payment yet"],
      ["Recurring", "2 payments over $1,000", "Not in the forecast · add as recurring"],
    ]);
    expect(rows[0]).toMatchObject({ href: "#accounts/connections", forecast: true, dismiss: VISA_LATE.text,
      headline: VISA_LATE.headline, why: VISA_LATE.why });
    expect(rows[1]).toMatchObject({ href: "#recurring", forecast: false, dismiss: BIG.text });
    expect(rows[1]).not.toHaveProperty("headline");
  });

  it("lists a recurring item's one missed payment with how late it is", () => {
    const [row] = attentionRows(fc({ missed: [missed(7, "Gym", "2026-06-12")] }), state(), [], NOW);
    expect(row).toMatchObject({ section: "Recurring", title: "Gym", sub: "5 days late · expected Jun\u00a012",
      href: "#recurring?item=7", forecast: false, dismiss: "missed:7:2026-06-12" });
  });

  it("groups two misses of one item into one row, put away until it misses again", () => {
    const misses = [missed(3, "Phone", "2026-06-05"), missed(7, "Gym", "2026-06-02"), missed(3, "Phone", "2026-05-05")];
    const rows = attentionRows(fc({ missed: misses }), state(), [], NOW);
    expect(pick(rows)).toEqual([["Recurring", "Phone", "2 missed since May\u00a05"], ["Recurring", "Gym", "15 days late · expected Jun\u00a02"]]);
    expect(rows[0]).toMatchObject({ href: "#recurring?item=3", dismiss: "missed:3:2026-06-05" });
    expect(attentionRows(fc({ missed: misses }), state(), ["missed:3:2026-05-05"], NOW)[0].held).toBe(false);
  });

  it("asks you to finish setting up while a step is left, and to review the forecast once all four are done", () => {
    const left = attentionRows(fc(), state({ setup: { ...DONE, budgets: false, recurring: false, dismissed: false } }), [], NOW);
    expect(left).toEqual([expect.objectContaining({ section: "Setup", title: "Finish setting up", sub: "2 of 4 done", dismiss: "setup", held: false })]);
    const done = attentionRows(fc(), state({ setup: { ...DONE, dismissed: false } }), [], NOW);
    expect(pick(done)).toEqual([["Setup", "Setup is done", "Review your forecast"]]);
  });

  it("leaves setup out once it's put away, unless its review was brought back, and without a bank", () => {
    expect(attentionRows(fc(), state(), [], NOW)).toEqual([]);
    expect(pick(attentionRows(fc(), state(), [], NOW, true))).toEqual([["Setup", "Setup is done", "Review your forecast"]]);
    expect(attentionRows(fc(), state({ connected: false, setup: { ...DONE, dismissed: false } }), [], NOW)).toEqual([]);
  });

  it("puts the sections in order: Forecast, Connections, Cards, Recurring, then setup", () => {
    const rows = attentionRows(fc({ accounts: [], warning_links: [BIG, VISA_LATE], missed: [missed(7, "Gym", "2026-06-12")] }),
      state({ sync_warnings: ["Sample Bank: the login expired"], setup: { ...DONE, dismissed: false } }), [], NOW);
    expect(rows.map((r) => r.section)).toEqual(["Forecast", "Connections", "Cards", "Recurring", "Recurring", "Setup"]);
    expect(rows.map((r) => r.title).slice(3)).toEqual(["2 payments over $1,000", "Gym", "Setup is done"]);
  });

  it("marks the rows put away as held, and counts the rest with the setup row", () => {
    const rows = attentionRows(fc({ warning_links: [BIG, VISA_LATE] }), state({ setup: { ...DONE, dismissed: false } }), [BIG.text], NOW);
    expect(rows.map((r) => [r.title, r.held])).toEqual([["Rewards Visa", false], ["2 payments over $1,000", true], ["Setup is done", false]]);
    expect(attentionCount(rows)).toBe(2);
  });
});

describe("listed", () => {
  const many = (n: number) => attentionRows(fc({ missed: Array.from({ length: n }, (_, i) => missed(i + 1, `Item ${i + 1}`, "2026-06-12")) }),
    state({ setup: { ...DONE, dismissed: false } }), ["missed:2:2026-06-12"], NOW);

  it("shows the first 7 rows and keeps the setup row, leaving the rest to Show N more", () => {
    const { rows, more } = listed(many(10));
    expect(rows).toHaveLength(SHOWN + 1);
    expect(rows.map((r) => r.title)).toEqual(["Item 1", "Item 3", "Item 4", "Item 5", "Item 6", "Item 7", "Item 8", "Setup is done"]);
    expect(more).toBe(2);
    expect(listed(many(10), { all: true })).toMatchObject({ more: 0 });
    expect(listed(many(10), { all: true }).rows).toHaveLength(10);
  });

  it("lists the rows put away too when asked, and nothing to cut under 7", () => {
    expect(listed(many(10), { all: true, held: true }).rows.map((r) => r.title)).toContain("Item 2");
    expect(listed(many(3))).toMatchObject({ more: 0 });
  });
});

describe("countLabel", () => {
  it("says one thing or several", () => {
    expect(countLabel(1)).toBe("1 thing needs attention");
    expect(countLabel(4)).toBe("4 things need attention");
  });
});

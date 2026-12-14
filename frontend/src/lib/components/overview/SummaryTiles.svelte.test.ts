// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", async (orig) => ({ ...(await orig()), api: vi.fn() }));

import { api } from "$lib/api";
import { thisMonth } from "$lib/format";
import { monthSpend } from "./monthSpend.svelte";
import SummaryTiles from "./SummaryTiles.svelte";

const month = thisMonth();
const networth = (history = [{ date: `${month}-01`, net: 90000, assets: 0, liabilities: 0 }, { date: `${month}-10`, net: 91250, assets: 0, liabilities: 0 }]) =>
  ({ today: `${month}-10`, net: 91250, assets: 0, liabilities: 0, groups: [], excluded: [], history, first_snapshot: null,
    change: { "30d": 1250, "90d": null, "1y": null } });
// The spending and investments tiles are left loading: these tests are net worth's.
const serve = (n: unknown) => vi.mocked(api).mockImplementation(((path: string) =>
  path === "/api/networth" ? Promise.resolve(n) : new Promise(() => {})) as never);
const tiles = () => render(SummaryTiles, { spend: monthSpend() });

beforeEach(() => { vi.mocked(api).mockReset(); });
afterEach(cleanup);

describe("SummaryTiles", () => {
  it("has a tile each for spending, net worth and investments, each asking for its own numbers once", async () => {
    serve(networth());
    tiles();
    expect(await screen.findByRole("link", { name: /^Net worth/ })).toHaveAttribute("href", "#networth");
    expect(vi.mocked(api).mock.calls.map((c) => String(c[0]).split("?")[0]).sort())
      .toEqual(["/api/budget", "/api/investments/summary", "/api/month_pace", "/api/networth"]);
  });

  it("shows net worth with its change this month", async () => {
    serve(networth());
    tiles();
    expect(await screen.findByText("$91,250")).toBeInTheDocument();
    expect(screen.getByText("+$1,250.00")).toBeInTheDocument();
    expect(screen.getByText("this month")).toBeInTheDocument();
  });

  it("says so when net worth can't load, and tries again", async () => {
    let down = true;
    vi.mocked(api).mockImplementation(((path: string) => path !== "/api/networth" ? new Promise(() => {})
      : down ? Promise.reject(new Error("down")) : Promise.resolve(networth())) as never);
    tiles();
    expect(await screen.findByText("Couldn’t load net worth")).toBeInTheDocument();
    down = false;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("link", { name: /^Net worth/ })).toBeInTheDocument();
  });

  it("shows no change for the month when there's no snapshot from before it", async () => {
    serve(networth([{ date: `${month}-05`, net: 90500, assets: 0, liabilities: 0 }, { date: `${month}-10`, net: 91250, assets: 0, liabilities: 0 }]));
    tiles();
    expect(await screen.findByText("No change yet this month")).toBeInTheDocument();
    expect(screen.queryByText("this month")).not.toBeInTheDocument();
  });

  it("says where the change starts from when the snapshot is much older than the month", async () => {
    serve(networth([{ date: "2000-01-01", net: 90000, assets: 0, liabilities: 0 }, { date: `${month}-10`, net: 91250, assets: 0, liabilities: 0 }]));
    tiles();
    expect(await screen.findByText("+$1,250.00")).toBeInTheDocument();
    expect(screen.getByText("since Jan 1, 2000")).toBeInTheDocument();
    expect(screen.queryByText("this month")).not.toBeInTheDocument();
  });
});

describe("SummaryTiles, phone variant", () => {
  it("is a list of rows to Budget, Investments and Net worth with whole-dollar totals", async () => {
    const pace = { month: `${month}`, spent: 2965.4, last_same_point: 0, prev_month: "2026-01" };
    const summary = { empty: false, total: 18903.2, day_change: 110.85, day_change_pct: 0.006, positions: [], movers: [], trend: [], market: "closed" };
    vi.mocked(api).mockImplementation(((path: string) =>
      path === "/api/networth" ? Promise.resolve(networth()) : path === "/api/month_pace" ? Promise.resolve(pace) : path.startsWith("/api/budget") ? Promise.resolve({ categories: [] })
      : path === "/api/investments/summary" ? Promise.resolve(summary) : new Promise(() => {})) as never);
    render(SummaryTiles, { spend: monthSpend(), variant: "phone" });
    expect(await screen.findByRole("link", { name: /^Spent in / })).toHaveAttribute("href", "#budget");
    expect(screen.getByRole("link", { name: /^Spent in / })).toHaveTextContent("$2,965");
    expect(await screen.findByRole("link", { name: /^Investments/ })).toHaveTextContent("+$110.85 today");
    expect(screen.getByRole("link", { name: /^Net worth/ })).toHaveAttribute("href", "#networth");
    expect(screen.getByRole("link", { name: /^Net worth/ })).toHaveTextContent("$91,250");
  });

  it("says a row couldn't load and tries again from its button", async () => {
    vi.mocked(api).mockImplementation(((path: string) => path === "/api/networth" ? Promise.reject(new Error("x")) : new Promise(() => {})) as never);
    render(SummaryTiles, { spend: monthSpend(), variant: "phone" });
    await userEvent.click(await screen.findByRole("button", { name: "Couldn’t load · Try again" }));
    expect(vi.mocked(api).mock.calls.filter((c) => c[0] === "/api/networth")).toHaveLength(2);
  });
});

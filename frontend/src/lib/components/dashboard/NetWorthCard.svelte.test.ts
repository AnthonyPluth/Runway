// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", async (orig) => ({ ...(await orig()), api: vi.fn() }));

import { api } from "$lib/api";
import type { NetWorth } from "$lib/components/networth/types";
import AccountsCard from "./AccountsCard.svelte";
import NetWorthCard from "./NetWorthCard.svelte";
import { forgetWorth, worth } from "./worth.svelte";

const TODAY = "2026-12-17";
const history = [
  { date: "2025-12-17", net: 100000, assets: 0, liabilities: 0 },
  { date: "2026-09-17", net: 108000, assets: 0, liabilities: 0 },
  { date: "2026-11-17", net: 109000, assets: 0, liabilities: 0 },
  { date: TODAY, net: 110000.5, assets: 0, liabilities: 0 },
];
const networth = (extra: Partial<NetWorth> = {}): NetWorth => ({
  today: TODAY, net: 110000.5, assets: 0, liabilities: 0, excluded: [], history, first_snapshot: null,
  change: { "30d": 1000.5, "90d": 2000.5, "1y": 10000.5 },
  change_since: { "30d": "2026-11-17", "90d": "2026-09-17", "1y": "2025-12-17" },
  groups: [
    { key: "cash", label: "Cash", side: "asset", total: 18060.55, items: [{ type: "account", id: "a", name: "Checking", value: 3240.55 }, { type: "account", id: "b", name: "Savings", value: 14820 }] },
    { key: "home", label: "Property", side: "asset", total: 412000, items: [{ type: "asset", id: 1, name: "Home", value: 412000 }] },
    { key: "credit", label: "Credit cards", side: "liability", total: 1342.18, items: [{ type: "account", id: "c", name: "Visa", value: 1342.18 }] },
    { key: "loans", label: "Loans", side: "liability", total: 0, items: [{ type: "account", id: "d", name: "Car loan", value: 0 }] },
  ],
  assets_list: [], loan_accounts: [], realie: { configured: false, used: 0, limit: 0 }, ...extra,
} as NetWorth);
const serve = (n: unknown) => vi.mocked(api).mockImplementation(((path: string) =>
  path === "/api/networth" ? Promise.resolve(n) : new Promise(() => {})) as never);
const card = () => render(NetWorthCard, { worth: worth() });

beforeEach(() => { vi.mocked(api).mockReset(); forgetWorth(); });
afterEach(cleanup);

describe("NetWorthCard", () => {
  it("shows net worth with its change over a year, linking to Accounts", async () => {
    serve(networth());
    card();
    expect(await screen.findByTestId("nw-amount")).toHaveTextContent("$110,000.50");
    expect(screen.getByTestId("nw-change")).toHaveTextContent(/^\+\$10,001 \(10\.0%\) over 1 year$/);
    expect(screen.getByRole("link", { name: "Accounts" })).toHaveAttribute("href", "#accounts");
    expect(screen.getByRole("slider", { name: /^Net worth: from \$100,000\.00 on Dec\s17,\s2025 to \$110,000\.50 on Dec\s17,\s2026$/ })).toBeInTheDocument();
  });

  it("offers the ranges the history has, and changes the figure and the line with them", async () => {
    serve(networth());
    card();
    await screen.findByTestId("nw-amount");
    expect(screen.getAllByRole("button").map((b) => b.textContent)).toEqual(["1M", "3M", "1Y"]);
    await userEvent.click(screen.getByRole("button", { name: "1M" }));
    expect(screen.getByRole("button", { name: "1M" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("nw-change")).toHaveTextContent(/^\+\$1,001 \(0\.9%\) over 1 month$/);
    expect(screen.getByRole("slider", { name: /^Net worth: from \$109,000\.00/ })).toBeInTheDocument();
  });

  it("leaves out a range with no change yet, and falls back to the first that has one", async () => {
    serve(networth({ change: { "30d": 1000.5, "90d": null, "1y": null } }));
    card();
    await screen.findByTestId("nw-amount");
    expect(screen.queryAllByRole("button")).toHaveLength(0);   // no choice to make with one range
    expect(screen.getByTestId("nw-change")).toHaveTextContent(/over 1 month$/);
  });

  it("says since when when the snapshot is much older than the range", async () => {
    serve(networth({ change_since: { "30d": "2026-10-01", "90d": "2026-09-17", "1y": "2025-12-17" } }));
    card();
    await userEvent.click(await screen.findByRole("button", { name: "1M" }));
    expect(screen.getByTestId("nw-change")).toHaveTextContent(/since Oct 1$/);
  });

  it("says the history builds up when there's no history yet", async () => {
    serve(networth({ history: [history[3]], change: { "30d": null, "90d": null, "1y": null } }));
    card();
    expect(await screen.findByTestId("nw-no-history")).toHaveTextContent("History builds up each day you open Runway");
    expect(screen.queryByTestId("nw-change")).not.toBeInTheDocument();
  });

  it("says so when net worth can't load, and tries again", async () => {
    let down = true;
    vi.mocked(api).mockImplementation(((path: string) => path !== "/api/networth" ? new Promise(() => {})
      : down ? Promise.reject(new Error("down")) : Promise.resolve(networth())) as never);
    card();
    expect(await screen.findByText("Couldn’t load net worth")).toBeInTheDocument();
    down = false;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByTestId("nw-amount")).toBeInTheDocument();
  });

  it("doesn't leave the last net worth on screen when a reload fails", async () => {
    serve(networth());
    const first = card();
    await screen.findByTestId("nw-amount");
    first.unmount();
    vi.mocked(api).mockImplementation(((path: string) => path === "/api/networth" ? Promise.reject(new Error("down")) : new Promise(() => {})) as never);
    card();
    expect(screen.getByTestId("nw-amount")).toBeInTheDocument();   // the last numbers, drawn at once while it reloads
    expect(await screen.findByText("Couldn’t load net worth")).toBeInTheDocument();
    expect(screen.queryByTestId("nw-amount")).not.toBeInTheDocument();
  });
});

describe("AccountsCard", () => {
  it("lists the types that hold something with their totals, each a link to Accounts, under a bar of the assets", async () => {
    serve(networth());
    render(AccountsCard, { worth: worth() });
    await screen.findByRole("link", { name: /^Cash/ });
    const rows = screen.getAllByRole("link", { name: /accounts?\b/ });
    expect(rows.map((r) => r.textContent?.replace(/\s+/g, " ").trim())).toEqual(["All accounts", "Cash 2 accounts $18,061", "Property 1 account $412,000", "Credit cards 1 account $1,342"]);
    expect(rows.every((r) => r.getAttribute("href") === "#accounts")).toBe(true);
    expect(screen.getByRole("img", { name: /^Assets by type: Cash 4%, Property 96%$/ })).toBeInTheDocument();
  });

  it("says so when the accounts can't load, and tries again", async () => {
    let down = true;
    vi.mocked(api).mockImplementation(((path: string) => path !== "/api/networth" ? new Promise(() => {})
      : down ? Promise.reject(new Error("down")) : Promise.resolve(networth())) as never);
    render(AccountsCard, { worth: worth() });
    expect(await screen.findByText("Couldn’t load accounts")).toBeInTheDocument();
    down = false;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("link", { name: /^Cash/ })).toBeInTheDocument();
  });
});

// @vitest-environment jsdom
import { cleanup, render, screen, within } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", async (orig) => ({ ...(await orig()), api: vi.fn() }));

import { api } from "$lib/api";
import { app } from "$lib/app.svelte";
import { thisMonth } from "$lib/format";
import type { Overview } from "$lib/types";
import CashFlowCard from "./CashFlowCard.svelte";
import ComingUpCard from "./ComingUpCard.svelte";
import ToReviewCard from "./ToReviewCard.svelte";

const tx = (id: string, payee: string, amount: number, category: string | null) =>
  ({ id, account_id: "a", posted: "2026-12-17", amount, description: payee, payee, category, needs_review: 1 });

beforeEach(() => { vi.mocked(api).mockReset(); });
afterEach(cleanup);

describe("ToReviewCard", () => {
  it("shows the first three waiting for review, each a link to the queue, and Review all with the count", async () => {
    vi.mocked(api).mockResolvedValue({ items: [tx("1", "Corner Cafe", -6.75, "Dining out"), tx("2", "Shell", -48.12, "Gas"), tx("3", "Unknown merchant", -23, null)], total: 7 } as never);
    render(ToReviewCard);
    expect(await screen.findByRole("link", { name: "Review all 7" })).toHaveAttribute("href", "#review");
    expect(api).toHaveBeenCalledWith("/api/transactions?review=1&limit=3&offset=0");
    const rows = within(screen.getByRole("list")).getAllByRole("link");
    expect(rows.map((r) => r.getAttribute("href"))).toEqual(["#review", "#review", "#review"]);
    expect(rows[0]).toHaveTextContent(/Corner Cafe\s*Dining out\s*−\$6\.75/);
    expect(rows[2]).toHaveTextContent(/Unknown merchant\s*Choose category/);
  });

  it("is left out when nothing is waiting, or the queue can't load", async () => {
    vi.mocked(api).mockResolvedValue({ items: [], total: 0 } as never);
    const { container, unmount } = render(ToReviewCard);
    await Promise.resolve(); await Promise.resolve();
    expect(container.querySelector("section")).toBeNull();
    unmount();
    vi.mocked(api).mockRejectedValue(new Error("down"));
    const again = render(ToReviewCard);
    await Promise.resolve(); await Promise.resolve();
    expect(again.container.querySelector("section")).toBeNull();
  });
});

describe("CashFlowCard", () => {
  const months = [["2026-07", 6300, 4920, 0.22], ["2026-08", 6300, 5610, 0.11], ["2026-09", 9450, 5080, 0.46], ["2026-10", 6300, 4470, 0.29],
    ["2026-11", 6300, 5240, 0.17], ["2026-12", 6300, 2965, 0.5294]].map(([month, income, spending, rate]) => ({ month, income, spending, net: Number(income) - Number(spending), rate }));

  it("shows six months of income against spending, with this month's figures, linking to Cash Flow", async () => {
    vi.mocked(api).mockResolvedValue({ months, year: {} } as never);
    render(CashFlowCard);
    expect(api).toHaveBeenCalledWith(`/api/reports/income?end=${thisMonth()}&months=6`);
    expect(await screen.findByText("Saved so far")).toBeInTheDocument();
    expect(screen.getByText("Saved so far").nextElementSibling).toHaveTextContent("53%");
    expect(screen.getByText("Income", { selector: "dt" }).nextElementSibling).toHaveTextContent("$6,300");
    expect(screen.getByText("Spending", { selector: "dt" }).nextElementSibling).toHaveTextContent("$2,965");
    expect(within(screen.getByRole("list", { name: "Income and spending by month" })).getAllByRole("listitem")).toHaveLength(6);
    expect(screen.getByRole("listitem", { name: "Dec: income $6,300, spending $2,965" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Cash Flow" })).toHaveAttribute("href", "#cashflow");
  });

  it("keeps the sign of a negative savings rate, so overspending doesn't read as breaking even", async () => {
    const deficit = [...months.slice(0, -1), { month: "2026-12", income: 3000, spending: 4500, net: -1500, rate: -0.5 }];
    vi.mocked(api).mockResolvedValue({ months: deficit, year: {} } as never);
    render(CashFlowCard);
    expect(await screen.findByText("Saved so far")).toBeInTheDocument();
    expect(screen.getByText("Saved so far").nextElementSibling).toHaveTextContent("−50%");
    expect(screen.getByRole("listitem", { name: "Dec: income $3,000, spending $4,500" })).toBeInTheDocument();
  });

  it("says so when it can't load, and tries again", async () => {
    vi.mocked(api).mockRejectedValueOnce(new Error("down")).mockResolvedValueOnce({ months, year: {} } as never);
    render(CashFlowCard);
    expect(await screen.findByText("Couldn’t load cash flow")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Saved so far")).toBeInTheDocument();
  });
});

describe("ComingUpCard", () => {
  const fc = (events: Overview["events"]): Overview => ({
    today: "2026-12-17", dates: ["2026-12-17", "2027-01-01"], total: [3000, 258], low: { date: "2027-01-01", balance: 258 },
    accounts: [{ id: "a", name: "Everyday Checking", kind: "checking", balance: 3000, balance_date: "2026-12-17" }],
    events, cards: [], unlinked_cards: [], warnings: [], warning_links: [], missed: [], budget: null,
  });

  it("lists the next items up to its limit, marks the lowest point and a late one, and links to Recurring", () => {
    app.state = { connected: true, forecast_cushion: 500 } as never;
    const events = [
      { date: "2026-12-17", name: "Electric", amount: -118, kind: "recurring", key: "e", balance_after: 2882, late_from: "Dec 15" },
      { date: "2026-12-22", name: "Visa statement", amount: -723.76, kind: "card", key: "v", balance_after: 2158 },
      { date: "2027-01-01", name: "Mortgage", amount: -1900, kind: "recurring", key: "m", balance_after: 258 },
      { date: "2027-01-03", name: "Paycheck", amount: 3150, kind: "recurring", key: "p", balance_after: 3408 },
      { date: "2027-01-08", name: "Streamly", amount: -15.49, kind: "recurring", key: "s", balance_after: 3392 },
    ] as Overview["events"];
    render(ComingUpCard, { fc: fc(events), limit: 4, onchange: vi.fn() });
    expect(screen.getByRole("link", { name: "Recurring" })).toHaveAttribute("href", "#recurring");
    expect(screen.getByText("Mortgage")).toBeInTheDocument();
    expect(screen.queryByText("Streamly")).not.toBeInTheDocument();
    expect(screen.getByText("Lowest point")).toBeInTheDocument();
    expect(screen.getByText("late")).toBeInTheDocument();
  });
});

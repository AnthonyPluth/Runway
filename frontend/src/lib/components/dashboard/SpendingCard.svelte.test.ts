// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", async (orig) => ({ ...(await orig()), api: vi.fn().mockResolvedValue({}) }));

import { api } from "$lib/api";
import { monthSpend } from "$lib/components/overview/monthSpend.svelte";
import { overBudget, overBudgetLine } from "./cards";
import SpendingCard from "./SpendingCard.svelte";

const mcat = (name: string, budget: number, spent: number, depth = 0) => ({ name, parent: null, path: [name], depth, top: name, has_children: false,
  budget, usual_budget: budget, month_budget: null, pay_with: null, rollover_from: null, carried: 0, usual_account: null, available: budget, spent, own_spent: spent, left: budget - spent, expected: 0 });
const paceData = { month: "2026-03", prev_month: "2026-02", this: [10, 200, 640], last: [12, 100, 500, 900, 1200], spent: 640, last_same_point: 500, last_total: 1200 };
const budgetData = (categories = [mcat("Dining", 400, 300), mcat("Travel", 600, 340)]) =>
  ({ month: "2026-03", days_in_month: 31, day: 3, categories, income: 0, income_rows: [], uncategorized: 0, pay_accounts: [] });
const monthData = (cats?: ReturnType<typeof mcat>[]) => vi.mocked(api).mockResolvedValueOnce(paceData).mockResolvedValueOnce(budgetData(cats));
const card = () => render(SpendingCard, { spend: monthSpend() });

beforeEach(() => { vi.mocked(api).mockClear(); cleanup(); });

describe("SpendingCard", () => {
  it("asks for the pace and the month's budgets, and for no transactions", () => {
    for (let i = 0; i < 2; i++) vi.mocked(api).mockReturnValueOnce(new Promise(() => {}));
    card();
    expect(vi.mocked(api).mock.calls.map((c) => String(c[0]).split("?")[0])).toEqual(["/api/month_pace", "/api/budget"]);
  });

  it("shows what's spent this month against the same day last month, both months as lines, linking to Budget", async () => {
    monthData();
    card();
    expect(await screen.findByTestId("spent")).toHaveTextContent("$640");
    expect(screen.getByText(/this month · \$140 more than this time in February/)).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Spending added up day by day: $640 so far in March, $500 at this point in February and $1,200 in all of it" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Budget" })).toHaveAttribute("href", "#budget");
  });

  it("names the categories over budget in one line, a link to Budget", async () => {
    monthData([mcat("Dining out", 220, 248), mcat("Groceries", 700, 612), mcat("Shopping", 250, 310), mcat("Coffee", 10, 30, 1)]);
    card();
    const line = await screen.findByTestId("over-budget");
    expect(line).toHaveTextContent("Over budget in Dining out and Shopping");
    expect(line).toHaveAttribute("href", "#budget");
  });

  it("has no over-budget line when nothing is over budget", async () => {
    monthData([mcat("Dining out", 220, 200), mcat("Groceries", 700, 700)]);
    card();
    // the last month drawn (the test before's, over budget) is on screen until this one arrives
    await waitFor(() => expect(screen.queryByTestId("over-budget")).not.toBeInTheDocument());
    expect(screen.getByTestId("spent")).toBeInTheDocument();
    expect(screen.queryByText(/Over budget/)).not.toBeInTheDocument();
  });

  it("says the spending couldn't load, and loads it on Try again", async () => {
    vi.mocked(api).mockRejectedValueOnce(new Error("down")).mockResolvedValueOnce(budgetData());
    card();
    expect(await screen.findByText("Couldn’t load spending")).toBeInTheDocument();
    monthData();
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByTestId("spent")).toHaveTextContent("$640");
    expect(screen.queryByText("Couldn’t load spending")).not.toBeInTheDocument();
    expect(api).toHaveBeenCalledTimes(4);   // each of the two requests once more
  });

  it("doesn't leave the last month's spending on screen when a reload fails", async () => {
    monthData();
    card();
    expect(await screen.findByTestId("spent")).toBeInTheDocument();
    cleanup();   // the Dashboard is drawn afresh after a change
    vi.mocked(api).mockRejectedValueOnce(new Error("down")).mockResolvedValueOnce(budgetData());
    card();
    expect(await screen.findByText("Couldn’t load spending")).toBeInTheDocument();
    expect(screen.queryByTestId("spent")).not.toBeInTheDocument();
  });
});

describe("overBudget", () => {
  it("counts top-level budgets spent past what's available, rolled-over money included", () => {
    const rolled = { ...mcat("Travel", 100, 150), available: 200 };
    expect(overBudget(budgetData([mcat("A", 100, 100.01), mcat("B", 100, 100), rolled, mcat("Sub", 10, 50, 1)]))).toEqual(["A"]);
    expect(overBudgetLine(budgetData([mcat("A", 1, 2), mcat("B", 1, 2), mcat("C", 1, 2)]))).toBe("Over budget in A, B and C");
    expect(overBudgetLine(budgetData([]))).toBe("");
  });
});

// @vitest-environment jsdom
import { render, screen, waitFor, within } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", () => ({ api: vi.fn(), newPage: vi.fn() }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));

import { api } from "$lib/api";
import { app } from "$lib/app.svelte";
import { tablet } from "$lib/rail.svelte";
import type { BudgetCategory, BudgetMonth } from "$lib/components/budget/types";
import { toast } from "svelte-sonner";
import Budget from "./Budget.svelte";

const cat = (name: string, extra: Partial<BudgetCategory> = {}): BudgetCategory => ({
  name, parent: null, path: [name], depth: 0, top: name, has_children: false, budget: null, pay_with: null, usual_account: null,
  rollover_from: null, carried: 0, available: null, spent: 0, own_spent: 0, left: null, expected: 0, usual_budget: null, month_budget: null, ...extra,
});
const month = (extra: Partial<BudgetMonth> = {}): BudgetMonth => ({
  month: "2026-03", days_in_month: 31, day: 10, income: 4000, uncategorized: 0, pay_accounts: [], income_rows: [],
  categories: [
    cat("Groceries", { budget: 500, spent: 200, left: 300, has_children: true }),
    cat("Produce", { parent: "Groceries", path: ["Groceries", "Produce"], depth: 1, top: "Groceries", spent: 50 }),
    cat("Dining", { budget: 100, spent: 160, left: -60 }),
    cat("Gas", { spent: 80 }),
    cat("Pets"),
  ],
  ...extra,
});
const serve = (m: BudgetMonth | ((path: string) => BudgetMonth)) => vi.mocked(api).mockImplementation(async (path: string, opts?: { method?: string }) => {
  if (path === "/api/categories") return [] as never;
  if (path.startsWith("/api/budget?") && !opts?.method) return (typeof m === "function" ? m(path) : m) as never;
  return {} as never;
});

// A row's budget: the field-like button that opens its editor.
const field = (name: string) => screen.getByRole("button", { name: new RegExp(`^Edit ${name} budget`) });
// Opens a row's editor, puts in `amount` (its usual amount, the editor's choice without a month of its own) and saves.
// jsdom can't lay out the popover, so it's shown as a browser would once placed (Floating UI leaves it hidden here).
async function editBudget(name: string, amount: string) {
  await userEvent.click(field(name));
  const box = screen.getByLabelText("Amount");
  await userEvent.clear(box);
  if (amount) await userEvent.type(box, amount);
  document.querySelectorAll<HTMLElement>("[data-bits-floating-content-wrapper]").forEach((el) => (el.style.visibility = "visible"));
  await userEvent.click(screen.getByRole("button", { name: "Save" }));
}

const showSubs = async (name: string) => { await userEvent.click(screen.getByRole("button", { name: `Show ${name} subcategories` })); };

beforeEach(() => {
  try { localStorage.removeItem("runway.budget.open"); } catch { /* none */ }
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-03-15T12:00:00") });
  vi.mocked(api).mockReset();
  vi.mocked(toast.error).mockClear();
  app.state = { connected: true };
});

afterEach(() => { vi.useRealTimers(); });

describe("Budget page", () => {
  it("shows the month's totals across the budgeted categories", async () => {
    serve(month());
    render(Budget);
    expect(await screen.findByRole("heading", { name: "Categories" })).toBeInTheDocument();
    expect(screen.getByText("$300", { selector: "p" })).toHaveTextContent("$300 left to spend");
    expect(screen.getByText(/^\$360 of \$600 · ▲ \$60 over in 1 budget · ahead of pace · the white tick is where today’s pace would put you$/)).toBeInTheDocument();
    expect(screen.getByText("21 days left")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "March" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Budget" })).toBeInTheDocument();
    expect(screen.getByText("March 2026")).toBeInTheDocument();
  });

  it("calls the total the month's when a budget has an amount of its own that month", async () => {
    serve(month({ categories: [cat("Groceries", { budget: 800, usual_budget: 500, month_budget: 800, spent: 200, left: 600 })] }));
    render(Budget);
    expect(await screen.findByText(/^\$200 of \$800 in Mar/)).toBeInTheDocument();
    expect(screen.getByText("$600", { selector: "p" })).toHaveTextContent("$600 left to spend");
  });

  it("puts each row's account in its editor: its own, else its parent's, else the one used most", async () => {
    app.state = { connected: true, brands: { c1: { initial: "V" }, c2: { initial: "A" }, b1: { initial: "C" } } };
    serve(month({
      pay_accounts: [{ id: "c1", name: "Visa", kind: "credit" }, { id: "c2", name: "Amex", kind: "credit" }, { id: "b1", name: "Checking", kind: "checking" }],
      categories: [
        cat("Groceries", { budget: 500, spent: 200, left: 300, has_children: true, pay_with: "c1" }),
        cat("Produce", { parent: "Groceries", path: ["Groceries", "Produce"], depth: 1, top: "Groceries", budget: 50, spent: 50, left: 0, usual_account: "b1" }),
        cat("Bakery", { parent: "Groceries", path: ["Groceries", "Bakery"], depth: 1, top: "Groceries", budget: 30, spent: 10, left: 20, pay_with: "c2" }),
        cat("Gas", { spent: 80, usual_account: "b1" }),
        cat("Pets", { spent: 20 }),
      ],
    }));
    const { container } = render(Budget);
    await screen.findByRole("heading", { name: "Categories" });
    expect(container.querySelectorAll("[data-account-badge]")).toHaveLength(0);   // not on the rows
    const accountOf = async (name: string) => {
      await userEvent.click(field(name));
      const title = document.querySelector("[data-budget-editor] [data-account-badge]")?.getAttribute("title") ?? null;
      await userEvent.keyboard("{Escape}");
      await waitFor(() => expect(document.querySelector("[data-budget-editor]")).toBeNull());
      return title;
    };
    const got = [];
    await showSubs("Groceries");
    for (const name of ["Groceries", "Produce", "Bakery", "Gas", "Pets"]) got.push(await accountOf(name));
    expect(got).toEqual(["Visa", "Visa", "Amex", "Checking", null]);
  });

  it("measures the headline's pace against the budgets plus what rolled over, like each row", async () => {
    serve(month({ categories: [cat("Groceries", { budget: 100, carried: 900, available: 1000, spent: 150, left: 850, rollover_from: "2026-01" })] }));
    render(Budget);
    expect(await screen.findByText(/under pace · the white tick/)).toBeInTheDocument();
  });

  describe("subcategories under their parent", () => {
    const open = () => { try { return JSON.parse(localStorage.getItem("runway.budget.open") ?? "[]") as string[]; } catch { return []; } };

    it("are collapsed by default, and open and close from the parent's button, which keeps its place in the list", async () => {
      serve(month());
      render(Budget);
      await screen.findByRole("heading", { name: "Categories" });
      expect(screen.queryByRole("link", { name: "Produce" })).not.toBeInTheDocument();
      expect(screen.getByRole("link", { name: "Groceries" })).toBeInTheDocument();
      await showSubs("Groceries");
      expect(screen.getByRole("link", { name: "Produce" })).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Hide Groceries subcategories" })).toHaveAttribute("aria-expanded", "true");
      await userEvent.click(screen.getByRole("button", { name: "Hide Groceries subcategories" }));
      expect(screen.queryByRole("link", { name: "Produce" })).not.toBeInTheDocument();
    });

    it("keep the parent's rolled-up figures while collapsed (its spent already includes theirs)", async () => {
      serve(month());
      render(Budget);
      await screen.findByRole("heading", { name: "Categories" });
      expect(field("Groceries")).toHaveTextContent("$200 of $500");
      expect(screen.getByText(/^\$300 left/, { selector: "[data-budget-under]" })).toBeInTheDocument();
      expect(field("Groceries")).toHaveAttribute("title", expect.stringContaining("$200 spent of $500"));
    });

    it("say so on the parent while collapsed when one is over budget", async () => {
      serve(month({ categories: [
        cat("Groceries", { budget: 500, spent: 200, left: 300, has_children: true }),
        cat("Produce", { parent: "Groceries", path: ["Groceries", "Produce"], depth: 1, top: "Groceries", budget: 30, spent: 50, left: -20 }),
      ] }));
      render(Budget);
      const b = await screen.findByRole("button", { name: "Show Groceries subcategories, 1 subcategory over budget" });
      expect(b.querySelector("[data-subs-over]")).not.toBeNull();
    });

    it("group under the parent's name when the parent has no budget of its own", async () => {
      serve(month({ categories: [
        cat("Groceries", { spent: 80, has_children: true }),
        cat("Produce", { parent: "Groceries", path: ["Groceries", "Produce"], depth: 1, top: "Groceries", budget: 30, spent: 20, left: 10 }),
      ] }));
      render(Budget);
      await screen.findByRole("heading", { name: "Categories" });
      const budgets = screen.getByRole("heading", { name: "Categories" }).closest("section")!;
      expect(within(budgets).getByRole("link", { name: "Groceries" })).toBeInTheDocument();
      expect(within(budgets).queryByRole("link", { name: "Produce" })).not.toBeInTheDocument();
      await showSubs("Groceries");
      expect(within(budgets).getByRole("link", { name: "Produce" })).toBeInTheDocument();
    });

    it("are remembered on the device, per parent", async () => {
      serve(month());
      const { unmount } = render(Budget);
      await screen.findByRole("heading", { name: "Categories" });
      await showSubs("Groceries");
      expect(open()).toEqual(["Groceries"]);
      unmount();
      render(Budget);
      expect(await screen.findByRole("link", { name: "Produce" })).toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: "Hide Groceries subcategories" }));
      expect(open()).toEqual([]);
    });

    it("still work when the device keeps nothing", async () => {
      const spy = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("full"); });
      serve(month());
      render(Budget);
      await screen.findByRole("heading", { name: "Categories" });
      await showSubs("Groceries");
      expect(screen.getByRole("link", { name: "Produce" })).toBeInTheDocument();
      spy.mockRestore();
    });
  });

  it("puts the even-pace marker halfway through today", async () => {
    serve(month({ day: 2 }));
    render(Budget);
    const marks = await screen.findAllByTitle("Where you'd be at an even pace today");
    expect(marks[0].style.left).toBe(`${((1.5 / 31) * 100).toFixed(1)}%`);
  });

  it("keeps the marker short of the end on the month's last day, and has none for a finished month", async () => {
    serve(month({ day: 31 }));
    const { unmount } = render(Budget);
    const marks = await screen.findAllByTitle("Where you'd be at an even pace today");
    expect(marks[0].style.left).toBe(`${((30.5 / 31) * 100).toFixed(1)}%`);
    unmount();
    vi.setSystemTime(new Date("2026-04-02T12:00:00"));
    render(Budget);
    await screen.findByRole("heading", { name: "Categories" });
    expect(screen.queryByTitle("Where you'd be at an even pace today")).not.toBeInTheDocument();
  });

  it("counts what's spent outside any budget as other spending, and mentions uncategorized", async () => {
    serve(month({ uncategorized: 25 }));
    render(Budget);
    expect(await screen.findByText(/^\$105 other spending, incl\. \$25 uncategorized/)).toBeInTheDocument();
  });

  it("puts budgeted categories under Budgets and spending without a budget under Not budgeted", async () => {
    serve(month());
    render(Budget);
    await screen.findByRole("heading", { name: "Categories" });
    const budgets = screen.getByRole("heading", { name: "Categories" }).closest("section")!;
    const not = screen.getByRole("heading", { name: /^Not budgeted · / }).closest("section")!;
    expect(within(budgets).getByRole("link", { name: "Groceries" })).toBeInTheDocument();
    expect(within(budgets).getByRole("link", { name: "Dining" })).toBeInTheDocument();
    expect(within(not).getByRole("link", { name: "Gas" })).toBeInTheDocument();
    expect(within(not).queryByRole("link", { name: "Pets" })).not.toBeInTheDocument();
    expect(within(not).getByRole("option", { name: "Pets" })).toBeInTheDocument();
  });

  it("totals what isn't budgeted in its title, with Uncategorized as a row that needs a category", async () => {
    serve(month({ uncategorized: 25 }));
    render(Budget);
    const not = (await screen.findByRole("heading", { name: "Not budgeted · $105" })).closest("section")!;
    const row = not.querySelector("[data-uncategorized]")!;
    expect(row).toHaveTextContent("Uncategorized");
    expect(row).toHaveTextContent("needs a category");
    expect(row).toHaveTextContent("$25");
    location.hash = "";
    await userEvent.click(within(row as HTMLElement).getByRole("link"));
    expect(location.hash).toBe("#transactions?category=__none__&from=2026-03-01&to=2026-03-31&scope=budget");
  });

  it("has no Uncategorized row when nothing is uncategorized", async () => {
    serve(month());
    const { container } = render(Budget);
    await screen.findByRole("heading", { name: "Categories" });
    expect(container.querySelector("[data-uncategorized]")).toBeNull();
    expect(screen.getByRole("heading", { name: "Not budgeted · $80" })).toBeInTheDocument();
  });

  it("says over by in amber, and stops the bar at the end of its track", async () => {
    serve(month());
    render(Budget);
    await screen.findByRole("heading", { name: "Categories" });
    const row = screen.getByRole("link", { name: "Dining" }).closest("[data-budget-row]")!;
    expect(within(row as HTMLElement).getByText("over by $60")).toHaveClass("text-warning");
    expect(within(row as HTMLElement).getByText("$160 of $100")).toBeInTheDocument();
    expect(within(row as HTMLElement).getByRole("img", { name: /of budget used/ }).firstElementChild).toHaveStyle({ width: "100%" });
    expect(within(row as HTMLElement).getByRole("img", { name: "160% of budget used" })).toBeInTheDocument();
  });

  it("counts the days left in the current month, and none for another month", async () => {
    serve((path) => month({ month: path.split("=")[1], day: path.endsWith("2026-02") ? 28 : 10, days_in_month: path.endsWith("2026-02") ? 28 : 31 }));
    render(Budget);
    expect(await screen.findByText("21 days left")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Previous month" }));
    await screen.findByText("February 2026");
    await waitFor(() => expect(screen.queryByText(/days? left$/)).not.toBeInTheDocument());
  });

  it("says so when there are no budgets", async () => {
    serve(month({ categories: [cat("Gas", { spent: 80 })] }));
    render(Budget);
    expect(await screen.findByText("No budgets yet. Set one below.")).toBeInTheDocument();
    expect(screen.getByText("Set a budget below")).toBeInTheDocument();
  });

  it.each([[true, "month first"], [false, "actions first"]])("puts the header's controls in focus order to match what's drawn (tablet: %s, %s)", async (rail) => {
    tablet.rail = rail;
    serve(month());
    render(Budget);
    await screen.findByText("March 2026");
    const suggest = screen.getByRole("button", { name: /Suggest budgets/ });
    const prev = screen.getByRole("button", { name: "Previous month" });
    expect(Boolean(suggest.compareDocumentPosition(prev) & Node.DOCUMENT_POSITION_PRECEDING)).toBe(rail);
    tablet.rail = false;
  });

  it("keeps the header on one row with a full-width month picker on a phone, and wraps as before elsewhere", async () => {
    serve(month());
    render(Budget);
    const prev = await screen.findByRole("button", { name: "Previous month" });
    const picker = prev.parentElement!;
    expect(picker).toHaveClass("phone:flex-1");
    expect(screen.getByText("March 2026")).toHaveClass("min-w-36", "phone:flex-1", "phone:min-w-0");
    const row = picker.parentElement!;
    expect(row).toHaveClass("flex-wrap", "gap-4", "phone:flex-nowrap", "phone:gap-2");
  });

  it("goes to the previous and next month", async () => {
    serve((path) => month({ month: path.split("=")[1] }));
    render(Budget);
    await screen.findByText("March 2026");
    await userEvent.click(screen.getByRole("button", { name: "Previous month" }));
    await screen.findByText("February 2026");
    expect(api).toHaveBeenCalledWith("/api/budget?month=2026-02");
    await userEvent.click(screen.getByRole("button", { name: "Next month" }));
    await userEvent.click(screen.getByRole("button", { name: "Next month" }));
    await screen.findByText("April 2026");
    await userEvent.click(screen.getByRole("button", { name: "Previous month" }));
    await screen.findByText("March 2026");
  });

  it("wraps from January to the year before", async () => {
    serve((path) => month({ month: path.split("=")[1] }));
    render(Budget);
    await screen.findByRole("heading", { name: "Categories" });
    for (let i = 0; i < 3; i++) await userEvent.click(screen.getByRole("button", { name: "Previous month" }));
    await screen.findByText("December 2025");
    for (let i = 0; i < 3; i++) await userEvent.click(screen.getByRole("button", { name: "Next month" }));
    await screen.findByText("March 2026");
  });

  it("saves a changed budget and shows the month again", async () => {
    serve(month());
    render(Budget);
    await screen.findByRole("heading", { name: "Categories" });
    vi.mocked(api).mockClear();
    await editBudget("Gas", "120");
    expect(api).toHaveBeenCalledWith("/api/budget", { method: "POST", body: { category: "Gas", amount: "120" } });
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Gas: usual amount $120 a month"));
    await waitFor(() => expect(api).toHaveBeenCalledWith("/api/budget?month=2026-03"));
  });

  it("says when saving a subcategory's budget raised its parent's, in the same toast", async () => {
    vi.mocked(toast.success).mockClear();
    vi.mocked(api).mockImplementation(async (path: string, opts?: { method?: string }) => {
      if (opts?.method === "POST") return { ok: true, raised: [{ category: "Groceries", amount: 550 }] } as never;
      return (path.startsWith("/api/budget?") ? month() : []) as never;
    });
    render(Budget);
    await screen.findByRole("heading", { name: "Categories" });
    await showSubs("Groceries");
    await editBudget("Produce", "350");
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Produce: usual amount $350 a month · Groceries usual amount raised to $550"));
    expect(toast.success).toHaveBeenCalledTimes(1);
  });

  describe("income", () => {
    const withIncome = (budget: number | null) => month({
      income: 3150,
      income_rows: [cat("Income", { budget, spent: 3150, own_spent: 3150, left: budget == null ? null : budget - 3150, expected: 3150 }),
        cat("Side gigs", { spent: 0 })],
    });

    it("has its own card after the categories, and the headline says what's come in of what's expected", async () => {
      serve(withIncome(6300));
      render(Budget);
      const group = await screen.findByRole("heading", { name: "Income" });
      expect(screen.getByRole("heading", { name: "Categories" }).compareDocumentPosition(group) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      expect(field("Income")).toHaveTextContent("$3,150 of $6,300");
      expect(screen.getByText("$3,150 to come · $3,150 scheduled", { selector: "[data-budget-under]" })).toBeInTheDocument();
      expect(screen.getByText(/\$3,150 money in of \$6,300 expected/)).toBeInTheDocument();
      expect(screen.getByText(/^\$360 of \$600 · ▲ \$60 over in 1 budget/)).toBeInTheDocument();
      const income = within(screen.getByLabelText("Category to budget")).getByRole("group", { name: "Income" });
      expect(within(income).getAllByRole("option").map((o) => o.textContent)).toEqual(["Side gigs"]);
    });

    it("says money in without an expected amount, and asks for the expected one on the Income row", async () => {
      serve(withIncome(null));
      render(Budget);
      await screen.findByRole("heading", { name: "Income" });
      expect(field("Income")).toHaveAccessibleName("Edit Income budget: Expected, not set, $3,150");
      expect(screen.getByText(/\$3,150 money in/)).toBeInTheDocument();
      expect(screen.queryByText(/expected$/)).not.toBeInTheDocument();
    });

    it("isn't there with no income budget and nothing come in", async () => {
      serve(month({ income: 0, income_rows: [cat("Income")] }));
      render(Budget);
      await screen.findByRole("heading", { name: "Categories" });
      expect(screen.queryByRole("heading", { name: "Income" })).not.toBeInTheDocument();
    });
  });

  it("removes a budget when its box is emptied", async () => {
    serve(month());
    render(Budget);
    await screen.findByRole("heading", { name: "Categories" });
    await editBudget("Dining", "");
    expect(api).toHaveBeenCalledWith("/api/budget", { method: "POST", body: { category: "Dining", amount: "" } });
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Dining budget removed"));
  });

  it("asks to pick a category before setting a budget for 'another category'", async () => {
    serve(month());
    render(Budget);
    await screen.findByRole("heading", { name: "Categories" });
    const box = screen.getByLabelText("Budget for the chosen category");
    await userEvent.type(box, "50");
    await userEvent.tab();
    expect(toast.error).toHaveBeenCalledWith("Choose a category first");
    await userEvent.selectOptions(screen.getByLabelText("Category to budget"), "Pets");
    await userEvent.clear(box);
    await userEvent.type(box, "40");
    await userEvent.tab();
    expect(api).toHaveBeenCalledWith("/api/budget", { method: "POST", body: { category: "Pets", amount: "40" } });
  });

  it("shows the error with a way to try again", async () => {
    vi.mocked(api).mockImplementation(async (path: string) => { if (path === "/api/categories") return [] as never; throw new Error("Server down"); });
    render(Budget);
    expect(await screen.findByText("Something went wrong: Server down")).toBeInTheDocument();
    serve(month());
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("heading", { name: "Categories" })).toBeInTheDocument();
  });

  describe("refreshing a month", () => {
    type Gate = { resolve: (m: BudgetMonth) => void; reject: (e: Error) => void };
    // A budget GET the test settles by hand; the first load (March) is served at once.
    function gated() {
      const gates: Record<string, Gate> = {};
      let firstLoad = false;
      vi.mocked(api).mockImplementation(async (path: string, opts?: { method?: string }) => {
        if (path === "/api/categories") return [] as never;
        if (path.startsWith("/api/budget?") && !opts?.method) {
          const m = path.split("=")[1];
          if (!firstLoad) { firstLoad = true; return month({ month: m }) as never; }
          return new Promise((resolve, reject) => { gates[m] = { resolve: resolve as Gate["resolve"], reject }; }) as never;
        }
        return {} as never;
      });
      return gates;
    }
    // The month on screen outlives a test (like a redraw), so each ends back on March.
    async function back(gates: Record<string, Gate>) {
      await userEvent.click(screen.getByRole("button", { name: "Previous month" }));
      await waitFor(() => expect(gates["2026-03"]).toBeDefined());
      gates["2026-03"].resolve(month());
      await screen.findByText("March 2026");
    }
    const mutationControls = () => [field("Gas"), field("Dining"),
      screen.getByLabelText("Budget for the chosen category"), screen.getByLabelText("Category to budget"),
      screen.getByRole("button", { name: "Suggest budgets" })];

    it("keeps the loaded month, labels it and locks edits while another month loads", async () => {
      const gates = gated();
      render(Budget);
      await screen.findByRole("heading", { name: "Categories" });
      await userEvent.click(screen.getByRole("button", { name: "Next month" }));
      expect(await screen.findByText("Loading April 2026…")).toBeInTheDocument();
      expect(screen.getByText("Showing March 2026")).toBeInTheDocument();
      expect(screen.getByText(/^\$360 of \$600/)).toBeInTheDocument();
      for (const el of mutationControls()) expect(el).toBeDisabled();
      expect(field("Groceries")).toBeDisabled();
      gates["2026-04"].resolve(month({ month: "2026-04" }));
      await screen.findByText("April 2026");
      expect(screen.queryByText("Loading April 2026…")).not.toBeInTheDocument();
      for (const el of mutationControls()) expect(el).toBeEnabled();
      await back(gates);
    });

    it("shows a failed month's alert over the old figures, and Retry asks for that month", async () => {
      const gates = gated();
      render(Budget);
      await screen.findByRole("heading", { name: "Categories" });
      await userEvent.click(screen.getByRole("button", { name: "Next month" }));
      await waitFor(() => expect(gates["2026-04"]).toBeDefined());
      gates["2026-04"].reject(new Error("Server down"));
      expect(await screen.findByRole("alert")).toHaveTextContent("Couldn’t load April 2026. Showing March 2026.");
      expect(screen.getByText("March 2026")).toBeInTheDocument();
      expect(screen.getByText(/^\$360 of \$600/)).toBeInTheDocument();
      for (const el of mutationControls()) expect(el).toBeDisabled();
      vi.mocked(api).mockClear();
      await userEvent.click(screen.getByRole("button", { name: "Retry" }));
      expect(api).toHaveBeenCalledWith("/api/budget?month=2026-04");
      expect(screen.getByText("Loading April 2026…")).toBeInTheDocument();
      gates["2026-04"].resolve(month({ month: "2026-04" }));
      await screen.findByText("April 2026");
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
      for (const el of mutationControls()) expect(el).toBeEnabled();
      await back(gates);
    });

    it("clears the failure and unlocks when you go back to the displayed month", async () => {
      const gates = gated();
      render(Budget);
      await screen.findByRole("heading", { name: "Categories" });
      await userEvent.click(screen.getByRole("button", { name: "Next month" }));
      await waitFor(() => expect(gates["2026-04"]).toBeDefined());
      gates["2026-04"].reject(new Error("Server down"));
      await screen.findByRole("alert");
      await userEvent.click(screen.getByRole("button", { name: "Back to March 2026" }));
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
      expect(screen.getByText("March 2026")).toBeInTheDocument();
      for (const el of mutationControls()) expect(el).toBeEnabled();
    });

    it("ignores a request that answers after a later one", async () => {
      const gates = gated();
      render(Budget);
      await screen.findByRole("heading", { name: "Categories" });
      await userEvent.click(screen.getByRole("button", { name: "Next month" }));
      await waitFor(() => expect(gates["2026-04"]).toBeDefined());
      await userEvent.click(screen.getByRole("button", { name: "Previous month" }));
      await waitFor(() => expect(gates["2026-02"]).toBeDefined());
      gates["2026-02"].resolve(month({ month: "2026-02" }));
      await screen.findByText("February 2026");
      gates["2026-04"].resolve(month({ month: "2026-04" }));
      await waitFor(() => expect(screen.getByText("February 2026")).toBeInTheDocument());
      expect(screen.queryByText("April 2026")).not.toBeInTheDocument();
      // and an earlier request failing late says nothing either
      for (const el of mutationControls()) expect(el).toBeEnabled();
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: "Next month" }));
      await waitFor(() => expect(gates["2026-03"]).toBeDefined());
      gates["2026-03"].resolve(month());
      await screen.findByText("March 2026");
    });

    it("does not show an older request's failure after a newer one succeeded", async () => {
      const gates = gated();
      render(Budget);
      await screen.findByRole("heading", { name: "Categories" });
      await userEvent.click(screen.getByRole("button", { name: "Next month" }));
      await waitFor(() => expect(gates["2026-04"]).toBeDefined());
      await userEvent.click(screen.getByRole("button", { name: "Previous month" }));
      await waitFor(() => expect(gates["2026-02"]).toBeDefined());
      gates["2026-02"].resolve(month({ month: "2026-02" }));
      await screen.findByText("February 2026");
      gates["2026-04"].reject(new Error("late"));
      await new Promise((r) => setTimeout(r, 0));
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: "Next month" }));
      await waitFor(() => expect(gates["2026-03"]).toBeDefined());
      gates["2026-03"].resolve(month());
      await screen.findByText("March 2026");
    });

    it("keeps a same-month refresh failure visible and edits locked until Retry works", async () => {
      let fail = false;
      vi.mocked(api).mockImplementation(async (path: string, opts?: { method?: string }) => {
        if (path === "/api/categories") return [] as never;
        if (path.startsWith("/api/budget?")) { if (fail) throw new Error("Server down"); return month() as never; }
        if (opts?.method === "POST") { fail = true; return { ok: true } as never; }
        return {} as never;
      });
      render(Budget);
      await screen.findByRole("heading", { name: "Categories" });
      await editBudget("Gas", "120");
      expect(await screen.findByRole("alert")).toHaveTextContent("Couldn’t refresh March 2026. Showing the last figures loaded.");
      for (const el of mutationControls()) expect(el).toBeDisabled();
      fail = false;
      await userEvent.click(screen.getByRole("button", { name: "Retry" }));
      await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
      for (const el of mutationControls()) expect(el).toBeEnabled();
    });
  });

  it("puts the month's money in beside the other spending in the headline", async () => {
    serve(month());
    render(Budget);
    expect(await screen.findByText(/\$4,000 money in/)).toBeInTheDocument();
    expect(screen.getByText(/\$4,000 money in/)).toHaveTextContent("$80 other spending");
    expect(screen.queryByText(/Money in this month/)).not.toBeInTheDocument();
  });
});

describe("Budget page", () => {
  it("has no sub-tab strip now that Recurring is a page of its own, and shows the month picker", async () => {
    serve(month());
    render(Budget);
    expect(screen.queryByRole("navigation", { name: "Budget" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Recurring|Bills/ })).not.toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Previous month" })).toBeInTheDocument();
  });

  it("asks you to connect a bank first, keeping the heading", async () => {
    app.state = { connected: false };
    serve(month());
    render(Budget);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Budget");
    expect(screen.getByText("Connect a bank to set a budget")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Connect a bank" })).toHaveAttribute("href", "#accounts/connections");
    expect(screen.queryByRole("heading", { name: "Categories" })).not.toBeInTheDocument();
  });
});

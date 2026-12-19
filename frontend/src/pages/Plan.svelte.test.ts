// @vitest-environment jsdom
import { render, screen } from "@testing-library/svelte";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", () => ({ api: vi.fn(), newPage: vi.fn() }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));

import { api } from "$lib/api";
import Plan from "./Plan.svelte";

const PLAN = {
  plan: { people: [{ name: "You", birth_year: 1986, retire_age: 65, savings: 12000 }], plan_to_age: 95, spending: 48000, return_before: 0.05,
    return_after: 0.04, volatility: 0.12, inflation: 0.025, income: [], events: [], assets: [] },
  is_default: true, current: 0, year: 2026, assets: [], computed: { annual_spending: 48000, yearly_savings: 12000, expected_return: 0.05 },
};

beforeEach(() => {
  vi.mocked(api).mockReset();
  vi.mocked(api).mockImplementation((async (path: string) => (path.startsWith("/api/investments?") ? { plan: PLAN, accounts: [] } : {})) as never);
});

describe("the Plan page", () => {
  it("is the retirement planner under its own heading, with no Net worth tabs", async () => {
    render(Plan);
    expect(screen.getByRole("heading", { level: 1, name: "Plan" })).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "Retirement planner" })).toBeInTheDocument();
    expect(screen.queryByRole("navigation")).not.toBeInTheDocument();
    expect(api).toHaveBeenCalledWith("/api/investments?period=1Y");
  });

  it("points at Investments when there's nothing invested yet", async () => {
    render(Plan);
    expect(await screen.findByText("Nothing to plan from yet")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Go to Investments" })).toHaveAttribute("href", "#investments");
    expect(screen.queryByText("Chance your money lasts")).not.toBeInTheDocument();
  });

  it("says it couldn't load the plan, with Retry, and tries again", async () => {
    vi.mocked(api).mockRejectedValueOnce(new Error("nope"));
    render(Plan);
    expect(await screen.findByText("Couldn’t load your plan.")).toBeInTheDocument();
    expect(screen.getByText("nope")).toBeInTheDocument();
    screen.getByRole("button", { name: "Retry" }).click();
    expect(await screen.findByRole("heading", { name: "Retirement planner" })).toBeInTheDocument();
  });
});

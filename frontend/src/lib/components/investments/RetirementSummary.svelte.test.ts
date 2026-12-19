// @vitest-environment jsdom
import { render, screen, within } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", () => ({ api: vi.fn(), newPage: vi.fn() }));

import { api } from "$lib/api";
import { data, homeAsset } from "../../../test/planner";
import { DOLLARS_KEY } from "./retirement";
import RetirementPlanner from "./RetirementPlanner.svelte";
import RetirementSummary from "./RetirementSummary.svelte";
import type { PlanData } from "./types";

const serve = (d: PlanData, accounts: object[] = []) => vi.mocked(api).mockImplementation((async (path: string) =>
  (path.startsWith("/api/investments?") ? { plan: d, accounts } : {})) as never);
beforeEach(() => { vi.mocked(api).mockReset(); localStorage.clear(); });

/** The headline the planner shows for the same data: the text of its three figures. */
function plannerFigures(d: PlanData) {
  const { unmount, container } = render(RetirementPlanner, { data: d });
  const text = Array.from(container.querySelectorAll(".flex.flex-wrap.gap-x-8 > div")).map((x) => x.textContent!.replace(/\s+/g, " ").trim());
  unmount();
  return text;
}

describe("Investments › Retirement", () => {
  it("shows the planner's own headline figures and verdict, as the planner words them", async () => {
    const d = data({ assets: [homeAsset()] });
    serve(d);
    const expected = plannerFigures(d);
    render(RetirementSummary);
    const card = await screen.findByTestId("retirement-summary");
    const figures = Array.from(card.querySelectorAll("dl > div")).map((x) => x.textContent!.replace(/\s+/g, " ").trim());
    expect(figures).toEqual(expected);
    expect(within(card).getByTestId("verdict").textContent).toMatch(/^(Likely|Uncertain|Unlikely)$/);
    expect(card).not.toHaveTextContent(/On track/);
  });

  it("starts from the invested figure and its accounts, and links to the planner under Plan", async () => {
    serve(data(), [{ id: "a", hidden: 0 }, { id: "b", hidden: 0 }]);
    render(RetirementSummary);
    expect(await screen.findByTestId("starting-from")).toHaveTextContent("Starting from $400,000 invested today (2 accounts)");
    const open = screen.getByRole("link", { name: /Open Plan/ });
    expect(open).toHaveAttribute("href", "#plan");
    expect(screen.queryByText(/goals/i)).not.toBeInTheDocument();
  });

  it("reads the dollars this browser looks at the plan in, as the planner does", async () => {
    const d = data({ assets: [homeAsset()] });
    serve(d);
    localStorage.setItem(DOLLARS_KEY, "future");
    const expected = plannerFigures(d);
    render(RetirementSummary);
    const card = await screen.findByTestId("retirement-summary");
    expect(Array.from(card.querySelectorAll("dl > div")).map((x) => x.textContent!.replace(/\s+/g, " ").trim())).toEqual(expected);
    expect(card).toHaveTextContent(/Invested at retirement · \d{4}/);
  });

  it("asks you to review Runway's figures in Plan while the plan is still its own guess, with no projection or verdict", async () => {
    serve(data({ is_default: true }));
    render(RetirementSummary);
    expect(await screen.findByTestId("retirement-review")).toHaveTextContent("Review your assumptions");
    expect(screen.queryByTestId("verdict")).not.toBeInTheDocument();
    expect(screen.queryByText("Chance your money lasts")).not.toBeInTheDocument();
  });

  it("says there's nothing to plan from when nothing is invested yet", async () => {
    serve(data({ is_default: true, current: 0 }));
    render(RetirementSummary);
    expect(await screen.findByTestId("retirement-empty")).toHaveTextContent("Nothing to plan from yet");
  });

  it("says what's missing when the ages can't be projected", async () => {
    serve(data({}, { people: [{ name: "Ann", birth_year: 0, retire_age: 65, savings: 0 }] }));
    render(RetirementSummary);
    expect(await screen.findByText("Enter a birth year and retirement age to see the projection.")).toBeInTheDocument();
    expect(screen.queryByTestId("verdict")).not.toBeInTheDocument();
  });

  it("says it couldn't load the plan, with the reason and Retry, and shows it once Retry works", async () => {
    serve(data());
    vi.mocked(api).mockRejectedValueOnce(new Error("Server down"));
    render(RetirementSummary);
    expect(await screen.findByText("Couldn’t load your retirement plan.")).toBeInTheDocument();
    expect(screen.getByText("Server down")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByTestId("retirement-summary")).toHaveTextContent("Chance your money lasts");
  });
});

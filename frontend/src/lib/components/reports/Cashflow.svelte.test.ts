// @vitest-environment jsdom
import { render, screen, within } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", () => ({ api: vi.fn(), newPage: vi.fn() }));

import { api } from "$lib/api";
import { txFilters } from "$lib/filters.svelte";
import { monthLabel, thisMonth } from "$lib/format";
import Cashflow from "./Cashflow.svelte";
import Status from "./Status.svelte";
import { reportState } from "./state.svelte";
import type { Cashflow as Flow, IncomeReport, MerchantsReport } from "./types";

const flow = (extra: Partial<Flow> = {}): Flow => ({
  month: "2026-03",
  income: [{ name: "Salary", value: 4000 }],
  spending: [{ name: "Housing", value: 1500, children: [{ name: "Rent", value: 1500 }] }, { name: "Food", value: 500, children: [] }],
  total_in: 4000, total_out: 2000, net: 2000, ...extra,
});
const income = (): IncomeReport => ({
  months: [{ month: "2026-02", income: 3900, spending: 2100, net: 1800, rate: 0.46 }, { month: "2026-03", income: 4000, spending: 2000, net: 2000, rate: 0.5 }],
  year: { year: 2026, months: 3, income: 12000, spending: 6000, net: 6000, rate: 0.5 },
});
const merchants = (): MerchantsReport => ({
  start: "2026-03-01", end: "2026-04-01", count: 2, total: 1700,
  merchants: [{ name: "Keystone Home Loans", total: 1500, count: 1, average: 1500, last: "2026-03-01", category: "Housing" },
    { name: "Fresh Fields Market", total: 200, count: 6, average: 33, last: "2026-03-20", category: "Food" }],
});
/** The three loads the tab makes, each answered by what its address asks for. */
const serve = (cf: Flow | (() => Promise<Flow>) = flow(), more: { income?: () => Promise<IncomeReport>; merchants?: () => Promise<MerchantsReport> } = {}) =>
  vi.mocked(api).mockImplementation(((url: string) => {
    if (url.startsWith("/api/cashflow")) return typeof cf === "function" ? cf() : Promise.resolve({ ...cf, month: cf.month === "2026-03" ? url.slice(-7) : cf.month });
    if (url.startsWith("/api/reports/income")) return (more.income ?? (() => Promise.resolve(income())))();
    return (more.merchants ?? (() => Promise.resolve(merchants())))();
  }) as never);
const fig = (name: string) => screen.getByText(name, { selector: "dt" }).nextElementSibling as HTMLElement;
beforeEach(() => { vi.mocked(api).mockReset(); reportState.month = "2026-03"; reportState.monthPicked = true; });
afterEach(() => { vi.useRealTimers(); });

describe("Cashflow report", () => {
  it("shows income, spending and what was saved, with the savings rate", async () => {
    serve();
    render(Cashflow);
    expect(await screen.findByText("Income", { selector: "dt" })).toBeInTheDocument();
    expect(fig("Income")).toHaveTextContent("$4,000");
    expect(fig("Spending")).toHaveTextContent("$2,000");
    expect(fig("Saved")).toHaveTextContent("$2,000");
    expect(screen.getByText("Left over", { exact: false, selector: "[data-verdict]" })).toHaveTextContent("Left over · Savings rate 50%");
    expect(api).toHaveBeenCalledWith("/api/cashflow?month=2026-03");
  });

  it("keeps a month that spent more than came in negative, and flags it", async () => {
    serve(flow({ total_in: 1000, total_out: 1500, net: -500 }));
    render(Cashflow);
    await screen.findByText("Income", { selector: "dt" });
    expect(fig("Saved")).toHaveTextContent("−$500");
    expect(fig("Saved")).toHaveClass("text-destructive");
    expect(screen.getByText("Spent more than came in", { exact: false, selector: "[data-verdict]" })).toHaveClass("text-destructive");
    expect(screen.getByText("Savings rate −50%", { exact: false })).toBeInTheDocument();
    expect(screen.queryByText(/▲/)).not.toBeInTheDocument();
  });

  it("frames a month still under way as so far, in muted text, even when more went out than came in", async () => {
    reportState.month = thisMonth();
    serve(flow({ month: thisMonth(), total_in: 0, total_out: 2140, net: -2140 }));
    render(Cashflow);
    const short = monthLabel(thisMonth()).split(" ")[0];
    const verdict = await screen.findByText(`Spent more than came in so far in ${short}`, { exact: false, selector: "[data-verdict]" });
    expect(verdict).not.toHaveClass("text-destructive");
    expect(fig("Saved")).toHaveTextContent("−$2,140");
    expect(fig("Saved")).not.toHaveClass("text-destructive");
    expect(screen.getByRole("heading", { name: `${short} so far` })).toBeInTheDocument();
  });

  it("says what's left over so far in the month under way", async () => {
    reportState.month = thisMonth();
    serve(flow({ month: thisMonth() }));
    render(Cashflow);
    expect(await screen.findByText(`Left over so far in ${monthLabel(thisMonth()).split(" ")[0]}`, { exact: false })).toBeInTheDocument();
  });

  it("rounds money in and out to whole dollars and derives what's left over from them, so the figures add up", async () => {
    serve(flow({ total_in: 1000.4, total_out: 499.6, net: 500.8 }));
    render(Cashflow);
    await screen.findByText("Income", { selector: "dt" });
    expect(fig("Income")).toHaveTextContent("$1,000");
    expect(fig("Spending")).toHaveTextContent("$500");
    expect(fig("Saved")).toHaveTextContent("$500");
  });

  it("charts six months of income against spending, ending at the month shown, as a slider with its values", async () => {
    serve();
    render(Cashflow);
    const chart = await screen.findByRole("slider", { name: "Income and spending, last six months" });
    expect(api).toHaveBeenCalledWith("/api/reports/income?end=2026-03&months=6");
    await userEvent.click(chart);
    chart.focus();
    await userEvent.keyboard("{ArrowLeft}");
    expect(chart).toHaveAttribute("aria-valuetext", "February 2026: $3,900");
  });

  it("lists where it went, biggest first, and opens a category's transactions", async () => {
    serve();
    render(Cashflow);
    const card = await screen.findByTestId("where-it-went");
    const rows = within(card).getAllByRole("button");
    expect(rows.map((r) => r.textContent?.trim())).toEqual(["Housing$1,500", "Food$500"]);
    await userEvent.click(rows[0]);
    expect(txFilters.transactions.category).toBe("Housing");
    expect(txFilters.transactions.from).toBe("2026-03-01");
  });

  it("lists the month's top merchants and asks for just that month", async () => {
    serve();
    render(Cashflow);
    const card = await screen.findByTestId("top-merchants");
    expect(await within(card).findByRole("button", { name: /Keystone Home Loans/ })).toHaveTextContent("Keystone Home Loans 1 transaction $1,500");
    expect(within(card).getByRole("button", { name: /Fresh Fields Market/ })).toHaveTextContent("Fresh Fields Market 6 transactions $200");
    expect(api).toHaveBeenCalledWith("/api/reports/merchants?start=2026-03-01&end=2026-04-01");
    expect(within(card).getByRole("link", { name: /Merchants/ })).toHaveAttribute("href", "#cashflow/merchants");
  });

  it("lists the same numbers as a table with shares and subcategories", async () => {
    serve();
    render(Cashflow);
    await userEvent.click(await screen.findByText("Show as table"));
    const table = screen.getByRole("table");
    expect(within(table).getByRole("row", { name: /Salary \$4,000 100%/ })).toBeInTheDocument();
    expect(within(table).getByRole("row", { name: /^Housing \$1,500 75%/ })).toBeInTheDocument();
    expect(within(table).getByRole("row", { name: /Housing\s*>\s*Rent\s+\$1,500 75%/ })).toBeInTheDocument();
    expect(within(table).getByRole("row", { name: /Food \$500 25%/ })).toBeInTheDocument();
    expect(within(table).getByRole("row", { name: /Left over \$2,000/ })).toBeInTheDocument();
  });

  it("says when the month has nothing in it, and only that", async () => {
    serve(flow({ income: [], spending: [], total_in: 0, total_out: 0, net: 0 }));
    render(Cashflow);
    expect(await screen.findByText(/Nothing in March 2026 ·/)).toBeInTheDocument();
    expect(screen.queryByText("Income", { selector: "dt" })).not.toBeInTheDocument();
    expect(screen.queryByTestId("where-it-went")).not.toBeInTheDocument();
    expect(screen.queryByTestId("top-merchants")).not.toBeInTheDocument();
  });

  it("says nothing's in the month under way yet", async () => {
    reportState.month = thisMonth();
    serve(flow({ month: thisMonth(), income: [], spending: [], total_in: 0, total_out: 0, net: 0 }));
    render(Cashflow);
    expect(await screen.findByText(`Nothing in ${monthLabel(thisMonth()).split(" ")[0]} yet ·`, { exact: false })).toBeInTheDocument();
  });

  it("steps back a month from the empty message", async () => {
    serve(flow({ income: [], spending: [], total_in: 0, total_out: 0, net: 0 }));
    render(Cashflow);
    await screen.findByText(/Nothing in March 2026/);
    serve(flow({ month: "2026-02" }));
    await userEvent.click(screen.getByRole("button", { name: "Go back a month" }));
    expect(api).toHaveBeenCalledWith("/api/cashflow?month=2026-02");
    expect(await screen.findByText("February 2026", { selector: "span" })).toBeInTheDocument();
    expect(screen.queryByText(/Nothing in/)).not.toBeInTheDocument();
  });

  it("loads another month when you move to it, for all three of its loads", async () => {
    serve();
    render(Cashflow);
    await screen.findByText("March 2026", { selector: "span" });
    serve(flow({ month: "2026-02" }));
    await userEvent.click(screen.getByRole("button", { name: "Previous month" }));
    expect(api).toHaveBeenCalledWith("/api/cashflow?month=2026-02");
    expect(api).toHaveBeenCalledWith("/api/reports/income?end=2026-02&months=6");
    expect(api).toHaveBeenCalledWith("/api/reports/merchants?start=2026-02-01&end=2026-03-01");
    expect(await screen.findByText("February 2026", { selector: "span" })).toBeInTheDocument();
    expect(reportState.month).toBe("2026-02");
  });

  it("says it couldn't load, with Retry and the error behind Details", async () => {
    serve(() => Promise.reject(new Error("Offline")));
    vi.spyOn(console, "error").mockImplementation(() => {});
    render(Cashflow);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Couldn’t load March 2026.");
    expect(within(alert).getByText("Offline")).not.toBeVisible();
    await userEvent.click(within(alert).getByText("Details"));
    expect(within(alert).getByText("Offline")).toBeVisible();
    serve();
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Income", { selector: "dt" })).toBeInTheDocument();
  });

  it("keeps the month picker on the month asked for when it fails to load, without the old month's numbers", async () => {
    serve();
    render(Cashflow);
    await screen.findByText("Income", { selector: "dt" });
    vi.spyOn(console, "error").mockImplementation(() => {});
    serve(() => Promise.reject(new Error("Offline")));
    await userEvent.click(screen.getByRole("button", { name: "Previous month" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn’t load February 2026.");
    expect(screen.getByText("February 2026", { selector: "span" })).toBeInTheDocument();
    expect(screen.queryByText("March 2026", { selector: "span" })).not.toBeInTheDocument();
    expect(screen.queryByText("Income", { selector: "dt" })).not.toBeInTheDocument();
  });

  it("fails and retries the six months and the top merchants on their own, leaving the figures", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    serve(flow(), { income: () => Promise.reject(new Error("no months")), merchants: () => Promise.reject(new Error("no merchants")) });
    render(Cashflow);
    await screen.findByText("Income", { selector: "dt" });
    const alerts = await screen.findAllByRole("alert");
    expect(alerts.map((a) => a.textContent)).toEqual([expect.stringContaining("Couldn’t load the six months."), expect.stringContaining("Couldn’t load the top merchants.")]);
    expect(fig("Spending")).toHaveTextContent("$2,000");
    serve();
    await userEvent.click(within(alerts[1]).getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("button", { name: /Keystone Home Loans/ })).toBeInTheDocument();
    await userEvent.click(within(screen.getByRole("alert")).getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("slider", { name: "Income and spending, last six months" })).toBeInTheDocument();
  });

  it("says a month with no merchants has none", async () => {
    serve(flow(), { merchants: () => Promise.resolve({ ...merchants(), merchants: [], count: 0, total: 0 }) });
    render(Cashflow);
    expect(await screen.findByText("No merchants in March 2026.")).toBeInTheDocument();
  });

  it("dims the last month while the next loads, and the picker still works", async () => {
    serve();
    render(Cashflow);
    await screen.findByText("Income", { selector: "dt" });
    let done!: (v: Flow) => void;
    serve(() => new Promise<Flow>((r) => { done = r; }));
    await userEvent.click(screen.getByRole("button", { name: "Previous month" }));
    const busy = screen.getByTestId("cashflow-summary");
    expect(busy).toHaveAttribute("aria-busy", "true");
    expect(busy).toHaveClass("opacity-60");
    expect(screen.getByRole("button", { name: "Previous month" })).toBeEnabled();
    done(flow({ month: "2026-02" }));
    expect(await screen.findByText("February 2026", { selector: "span" })).toBeInTheDocument();
    await vi.waitFor(() => expect(fig("Income").closest("[aria-busy]")).toHaveAttribute("aria-busy", "false"));
  });

  it("dims and drills each section by its own load: old merchants never pass for the new month's", async () => {
    serve();
    render(Cashflow);
    const card = await screen.findByTestId("top-merchants");
    await within(card).findByRole("button", { name: /Keystone Home Loans/ });
    let done!: (v: MerchantsReport) => void;
    serve(flow(), { merchants: () => new Promise<MerchantsReport>((r) => { done = r; }) });
    await userEvent.click(screen.getByRole("button", { name: "Previous month" }));
    await screen.findByText("February 2026", { selector: "span" });
    await vi.waitFor(() => expect(screen.getByTestId("cashflow-summary")).toHaveAttribute("aria-busy", "false"));
    expect(card).toHaveAttribute("aria-busy", "true");
    expect(card).toHaveClass("opacity-60");
    await userEvent.click(within(card).getByRole("button", { name: /Keystone Home Loans/ }));
    expect(txFilters.transactions.from).toBe("2026-03-01");
    done({ ...merchants(), start: "2026-02-01", end: "2026-03-01" });
    await vi.waitFor(() => expect(card).toHaveAttribute("aria-busy", "false"));
    expect(card).not.toHaveClass("opacity-60");
    await userEvent.click(within(card).getByRole("button", { name: /Keystone Home Loans/ }));
    expect(txFilters.transactions.from).toBe("2026-02-01");
  });

  it("ignores an older merchants answer that lands after a newer one", async () => {
    serve();
    render(Cashflow);
    const card = await screen.findByTestId("top-merchants");
    await within(card).findByRole("button", { name: /Keystone Home Loans/ });
    const late: Array<(v: MerchantsReport) => void> = [];
    serve(flow(), { merchants: () => new Promise<MerchantsReport>((r) => { late.push(r); }) });
    await userEvent.click(screen.getByRole("button", { name: "Previous month" }));
    await userEvent.click(screen.getByRole("button", { name: "Previous month" }));
    await vi.waitFor(() => expect(late).toHaveLength(2));
    late[1]({ ...merchants(), merchants: [{ ...merchants().merchants[1], name: "Newer Cafe" }] });
    await within(card).findByRole("button", { name: /Newer Cafe/ });
    late[0](merchants());
    await Promise.resolve();
    expect(within(card).queryByRole("button", { name: /Keystone Home Loans/ })).not.toBeInTheDocument();
  });

  it("knows the month has rolled over: the new month is partial, the one just ended is not", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "Date"] });
    vi.setSystemTime(new Date("2026-09-30T23:59:00"));
    reportState.month = "2026-09"; reportState.monthPicked = false;
    serve(flow({ month: "2026-09", total_in: 1000, total_out: 1500, net: -500 }));
    render(Cashflow);
    expect(await screen.findByText("September so far")).toBeInTheDocument();
    vi.setSystemTime(new Date("2026-10-01T00:01:00"));
    await vi.advanceTimersByTimeAsync(60_000);
    expect(await screen.findByText("October so far")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Previous month" }));
    expect(await screen.findByRole("heading", { name: "Summary" })).toBeInTheDocument();
    expect(screen.getByText("Spent more than came in", { exact: false, selector: "[data-verdict]" })).toHaveClass("text-destructive");
    expect(fig("Saved")).toHaveClass("text-destructive");
  });

  it("moves on to the new month when the calendar does, unless a month was picked", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "Date"] });
    vi.setSystemTime(new Date("2026-09-30T23:59:00"));
    reportState.month = "2026-09"; reportState.monthPicked = false;
    serve(flow({ month: "2026-09" }));
    render(Cashflow);
    expect(await screen.findByText("September so far")).toBeInTheDocument();
    vi.setSystemTime(new Date("2026-10-01T00:01:00"));
    await vi.advanceTimersByTimeAsync(60_000);
    expect(api).toHaveBeenCalledWith("/api/cashflow?month=2026-10");
    expect(await screen.findByText("October so far")).toBeInTheDocument();
    reportState.month = "2026-08"; reportState.monthPicked = true;
    vi.mocked(api).mockClear();
    vi.setSystemTime(new Date("2026-11-01T00:01:00"));
    await vi.advanceTimersByTimeAsync(60_000);
    expect(api).not.toHaveBeenCalled();
  });
});

describe("report Status", () => {
  it("Status shows a placeholder block until there's an error, then an alert with a retry", async () => {
    const retry = vi.fn();
    const { unmount } = render(Status, { error: null, retry });
    expect(screen.getByRole("status")).toHaveTextContent("Loading…");
    expect(screen.getByRole("status")).toHaveClass("animate-pulse", "motion-reduce:animate-none");
    unmount();
    render(Status, { error: new Error("bad"), retry });
    expect(screen.getByRole("alert")).toHaveTextContent(/^Couldn’t load this report\./);
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(retry).toHaveBeenCalled();
  });

  it("compact, it's a line with no placeholder while loading", () => {
    const { container } = render(Status, { error: null, retry: () => {}, compact: true });
    expect(container.textContent).toBe("");
    expect(screen.queryByRole("status")).toBeNull();
  });
});

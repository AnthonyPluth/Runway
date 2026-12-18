// @vitest-environment jsdom
import { cleanup, render, screen, waitFor, within } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", async (orig) => ({ ...(await orig()), api: vi.fn(), newPage: vi.fn() }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));

import { api } from "$lib/api";
import { app, overviewMemory, route } from "$lib/app.svelte";
import { viewport } from "$lib/phone.svelte";
import { forecastSheet, setupReview } from "$lib/components/overview/forecastSheet.svelte";
import { currentCount, resetAttention } from "$lib/components/shell/shell.svelte";
import type { Overview as OverviewData } from "$lib/types";
import { toast } from "svelte-sonner";
import Dashboard from "./Dashboard.svelte";

const TODAY = "2026-09-30";
const fc = (extra: Partial<OverviewData> = {}): OverviewData => ({
  today: TODAY, dates: [TODAY, "2026-10-01"], total: [1000, 900], low: { date: "2026-10-01", balance: 900 },
  accounts: [{ id: "chk", name: "Checking", kind: "checking", balance: 1000, balance_date: TODAY }],
  events: [{ date: "2026-10-01", name: "Rent", amount: -100, kind: "recurring", key: "rec:1:2026-10-01", balance_after: 900, recurring_id: 1 }],
  cards: [], unlinked_cards: [], warnings: [], warning_links: [], missed: [], budget: null, ...extra,
});
const serve = (data: () => OverviewData) => vi.mocked(api).mockImplementation(async (path: string, opts?: { method?: string }) => {
  if (opts?.method) return { ok: true } as never;
  if (path.startsWith("/api/overview")) return data() as never;
  if (path === "/api/accounts") return [] as never;
  return new Promise(() => {}) as never;
});

const forecast = (days: number, balance: number): OverviewData => ({
  today: "2026-03-15", dates: Array.from({ length: days }, (_, i) => new Date(Date.UTC(2026, 2, 15 + i)).toISOString().slice(0, 10)),
  total: Array.from({ length: days }, () => balance), low: { date: "2026-03-15", balance },
  accounts: [{ id: "chk", name: "Everyday Checking", kind: "checking", balance }],
  events: [], cards: [], warnings: [], warning_links: [],
});

Object.assign(SVGElement.prototype, { getBBox: () => ({ x: 0, y: 0, width: 0, height: 0 }) });

// "What the forecast counts" is a sheet: open it.
const openCounts = async () => userEvent.click(await screen.findByRole("button", { name: "What the forecast counts" }));
// The cards' titles, in the order they're drawn.
const cardTitles = () => screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent);

beforeEach(() => {
  vi.mocked(api).mockReset(); resetAttention();
  vi.mocked(toast).mockClear();
  vi.mocked(toast.error).mockClear();
  overviewMemory.horizon = null; overviewMemory.last = null;
  app.state = { connected: true, primary_account: "chk", horizon_days: 90, setup: { bank: true, primary: true, recurring: true, budgets: true, dismissed: false } };
});
afterEach(() => { cleanup(); forecastSheet.open = false; setupReview.open = false; route.page = "dashboard"; route.sub = ""; document.body.style.pointerEvents = ""; viewport.phone = false; });

describe("Dashboard", () => {
  it("leads with net worth, then the forecast, spending, cash flow and accounts in two columns", async () => {
    serve(() => fc());
    render(Dashboard);
    expect(await screen.findByRole("heading", { level: 1, name: "Dashboard" })).toHaveClass("sr-only");
    expect(cardTitles()).toEqual(["Net worth", "Spending", "Cash flow", "Cash forecast", "Coming up", "Accounts"]);
    expect(screen.getByTestId("dashboard").firstElementChild!.firstElementChild).toBe(screen.getByTestId("networth-card"));
  });

  it("asks for each card's numbers once: the forecast, the month's pace and budget, net worth, the review queue and cash flow", async () => {
    serve(() => fc());
    render(Dashboard);
    await screen.findByRole("heading", { level: 1, name: "Dashboard" });
    await waitFor(() => expect(api).toHaveBeenCalledWith("/api/networth"));
    const paths = vi.mocked(api).mock.calls.map((c) => String(c[0]));
    expect(paths.filter((p) => p === "/api/month_pace")).toHaveLength(1);
    expect(paths.filter((p) => p.startsWith("/api/budget?"))).toHaveLength(1);
    expect(paths.filter((p) => p === "/api/networth")).toHaveLength(1);   // shared by Net worth and Accounts
    expect(paths.filter((p) => p.startsWith("/api/transactions?review=1"))).toHaveLength(1);
    expect(paths.filter((p) => p.startsWith("/api/reports/income?"))).toHaveLength(1);
  });

  it("welcomes a new user with the checklist before a bank is connected, and asks for nothing else", async () => {
    app.state = { ...app.state!, connected: false, setup: { bank: false, primary: false, recurring: false, budgets: false, dismissed: false } };
    serve(() => fc());
    render(Dashboard);
    expect(screen.getByText("Welcome to Runway")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Connect" })).toHaveAttribute("href", "#accounts/connections");
    expect(screen.queryByTestId("networth-card")).not.toBeInTheDocument();
  });

  it("holds the page's place while the forecast loads", async () => {
    vi.mocked(api).mockImplementation(() => new Promise(() => {}) as never);
    const { container } = render(Dashboard);
    expect(container.querySelector("[aria-busy=true]")).not.toBeNull();
    expect(screen.queryByTestId("balance-card")).not.toBeInTheDocument();
  });

  it("says the forecast couldn't load, and draws it once Try again works", async () => {
    let fail = true;
    vi.mocked(api).mockImplementation(async (path: string) => {
      if (path.startsWith("/api/overview")) { if (fail) throw new Error("Service unavailable"); return fc() as never; }
      return new Promise(() => {}) as never;
    });
    render(Dashboard);
    expect(await screen.findByText("Something went wrong: Service unavailable")).toBeInTheDocument();
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByTestId("balance-card")).toBeInTheDocument();
  });

  it("shows the setup checklist to a new user still setting up", async () => {
    app.state = { ...app.state!, setup: { bank: true, primary: true, recurring: false, budgets: false, dismissed: false } };
    serve(() => fc());
    render(Dashboard);
    expect(await screen.findByText("Finish setting up")).toBeInTheDocument();
  });

  it("says how much of the balance is pending", async () => {
    serve(() => fc({ accounts: [{ ...fc().accounts[0], balance: 625, pending: -375 }] }));
    const { unmount } = render(Dashboard);
    expect(await screen.findByText("Balance as of today, including −$375.00 pending")).toBeInTheDocument();
    unmount();
    serve(() => fc());
    render(Dashboard);
    // with nothing pending and a balance from today, the date isn't said
    expect(await screen.findByText(/stays above/)).toBeInTheDocument();
    expect(screen.queryByText(/Balance as of/)).not.toBeInTheDocument();
  });

  it("draws one line, with no budget line or on-budget figures beside the balances", async () => {
    serve(() => fc({ events: [{ date: "2026-10-01", account_id: "chk", name: "Rent", amount: -200, kind: "recurring", key: "r", balance_after: 800 }],
      budget: { monthly: 500, used: [{ category: "Groceries", amount: 500, account_id: "chk", account: "Checking", chosen: true }], skipped: [] } }));
    render(Dashboard);
    await openCounts();
    expect(await screen.findByText(/Recurring bills and income, plus \$500 a month of budgeted spending/)).toBeInTheDocument();
    expect(screen.queryByText("If you stick to your budget")).not.toBeInTheDocument();
    expect(screen.queryByText(/on budget/)).not.toBeInTheDocument();
    expect(screen.queryByText("Day by day")).not.toBeInTheDocument();
  });

  it("adds the forecast up in What the forecast counts: today's balance, money in, payments by kind, the last balance", async () => {
    serve(() => fc({
      dates: [TODAY, "2026-10-01", "2026-10-09"], total: [1000, 900, 2550], low: { date: "2026-10-01", balance: 900 },
      events: [
        { date: "2026-10-01", name: "Rent", amount: -100, kind: "recurring", key: "r", balance_after: 900 },
        { date: "2026-10-05", name: "Paycheck", amount: 2000, kind: "recurring", key: "p", balance_after: 2900 },
        { date: "2026-10-08", name: "Visa statement", amount: -300, kind: "card", key: "c", balance_after: 2600, estimated: true },
      ],
      spend: { "2026-10-02": 30, "2026-10-03": 20 },
      unlinked_cards: [{ id: "amex", name: "Amex" }] as OverviewData["unlinked_cards"],
    }));
    render(Dashboard);
    await openCounts();
    const sheet = await screen.findByRole("dialog", { name: "What the forecast counts" });
    const row = (label: RegExp) => within(sheet).getByText(label).closest("div")!;
    expect(row(/^Balance today$/)).toHaveTextContent("$1,000.00");
    expect(row(/^Money in · 1 item$/)).toHaveTextContent("+$2,000.00");
    expect(row(/^Bills and other payments · 1 item$/)).toHaveTextContent("−$100.00");
    expect(row(/^Card payments · 1 payment$/)).toHaveTextContent("−$300.00");
    expect(row(/^Budgeted spending from the account$/)).toHaveTextContent("−$50.00");
    expect(within(sheet).queryByText("Other adjustments")).not.toBeInTheDocument();   // the lines add up
    expect(row(/^Balance on Oct\s9$/)).toHaveTextContent("$2,550.00");
    expect(row(/^Lowest on the way/)).toHaveTextContent("$900.00");
    expect(within(sheet).getByText(/Amex: not in the forecast until it has a statement\./)).toBeInTheDocument();
    expect(within(sheet).getByRole("link", { name: "Enter one" })).toHaveAttribute("href", "#accounts/connections?account=amex");
    expect(within(sheet).queryByText(/paying account/)).not.toBeInTheDocument();
    // every scheduled item, behind a disclosure
    await userEvent.click(within(sheet).getByText("See each scheduled item"));
    expect(within(sheet).getByText(/Visa statement/)).toHaveTextContent(/Visa statement\s*· estimate/);
  });

  it("names the cards the forecast leaves out: one without a paying account, or several without a statement", async () => {
    serve(() => fc({ cards_without_payer: [{ id: "visa", name: "Visa" }] }));
    render(Dashboard);
    await openCounts();
    let sheet = await screen.findByRole("dialog", { name: "What the forecast counts" });
    expect(within(sheet).getByText(/Visa: not in the forecast until it has a paying account\./)).toBeInTheDocument();
    expect(within(sheet).getByRole("link", { name: "Choose one" })).toHaveAttribute("href", "#accounts/connections");
    expect(within(sheet).queryByText(/a statement/)).not.toBeInTheDocument();
    cleanup();
    serve(() => fc({
      unlinked_cards: [{ id: "amex", name: "Amex" }, { id: "disc", name: "Discover" }] as OverviewData["unlinked_cards"],
      cards_without_payer: [{ id: "visa", name: "Visa" }, { id: "mc", name: "Mastercard" }],
    }));
    render(Dashboard);
    await openCounts();
    sheet = await screen.findByRole("dialog", { name: "What the forecast counts" });
    expect(within(sheet).getByText(/Amex, Discover: not in the forecast until each has a statement\./)).toBeInTheDocument();
    expect(within(sheet).getByRole("link", { name: "Enter one" })).toHaveAttribute("href", "#accounts/connections");
    expect(within(sheet).getByText(/Visa, Mastercard: not in the forecast until each has a paying account\./)).toBeInTheDocument();
  });

  it("says what the parts don't explain, so the lines still add up", async () => {
    serve(() => fc({ total: [1000, 880] }));   // Rent is −100, the last balance 880
    render(Dashboard);
    await openCounts();
    expect((await screen.findByText("Other adjustments")).closest("div")).toHaveTextContent("−$20.00");
  });

  it("links the forecast to its full schedule, and Coming up to Recurring", async () => {
    serve(() => fc());
    render(Dashboard);
    expect(await screen.findByRole("link", { name: "Full schedule" })).toHaveAttribute("href", "#transactions?view=scheduled&days=90");
    const coming = screen.getByTestId("coming-up");
    expect(within(coming).getByRole("link", { name: "Recurring" })).toHaveAttribute("href", "#recurring");
  });

  it("lists the next five items coming up on a computer", async () => {
    const many = Array.from({ length: 8 }, (_, i) => ({ date: `2026-10-0${i + 1}`, name: `Bill ${i}`, amount: -10, kind: "recurring", key: `k${i}`, balance_after: 900 }));
    serve(() => fc({ events: many }));
    render(Dashboard);
    await screen.findByTestId("coming-up");
    expect(within(screen.getByTestId("coming-up")).getAllByText(/^Bill \d$/)).toHaveLength(5);
  });

  it("points to Budget when there are no budgets for the forecast to spend", async () => {
    serve(() => fc({ budget: null }));
    render(Dashboard);
    await openCounts();
    expect(await screen.findByRole("link", { name: "set budgets" })).toHaveAttribute("href", "#budget");
  });

  it("says why a budget on a card paid from outside the forecast is left out", async () => {
    serve(() => fc({ budget: { monthly: 0, used: [],
      skipped: [{ category: "Groceries", reason: "its card isn't paid from a forecast account" }] } }));
    render(Dashboard);
    await openCounts();
    expect(await screen.findByText(/Left out: Groceries, whose card isn't paid from a forecast account\./)).toBeInTheDocument();
  });

  it("rounds a low the balance stays above down, and says a negative low to the cent", async () => {
    vi.mocked(api).mockImplementation(async (path: string) => {
      if (path === "/api/overview?days=90") return forecast(90, 4820.55) as never;
      return new Promise(() => {}) as never;
    });
    const { unmount } = render(Dashboard);
    expect(await screen.findByText(/stays above \$4,820 for 3\smonths/)).toBeInTheDocument();
    unmount();
    vi.mocked(api).mockImplementation(async (path: string) => {
      if (path === "/api/overview?days=90") return forecast(90, -12.2) as never;
      return new Promise(() => {}) as never;
    });
    render(Dashboard);
    expect(await screen.findByText(/dips to -\$12\.20 today/)).toBeInTheDocument();
  });

  it("keeps the forecast on screen while another length loads", async () => {
    let answer: (fc: OverviewData) => void = () => {};
    vi.mocked(api).mockImplementation(async (path: string) => {
      if (path === "/api/overview?days=90") return forecast(90, 1000) as never;
      if (path === "/api/overview?days=30") return new Promise((r) => { answer = r as typeof answer; }) as never;
      return new Promise(() => {}) as never;
    });
    render(Dashboard);
    expect(await screen.findByText(/stays above \$1,000 for 3\smonths/)).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Forecast range" }), "30");
    expect(api).toHaveBeenCalledWith("/api/overview?days=30");
    expect(screen.getByText(/stays above \$1,000 for 3\smonths/)).toBeInTheDocument();
    expect(screen.getByTestId("balance-card").closest("[aria-busy=true]")).toBeNull();

    answer(forecast(30, 2000));
    expect(await screen.findByText(/stays above \$2,000 for 1\smonth/)).toBeInTheDocument();
  });

  it("leaves Needs attention's alerts to the shell: no alert list or dismiss buttons on the page", async () => {
    const W1 = "Enter Visa’s latest statement so its payment is in the forecast.";
    app.state = { ...app.state!, setup: { bank: true, primary: true, recurring: true, budgets: true, dismissed: true } };
    serve(() => fc({ warnings: [W1], warning_links: [{ text: W1, href: "#accounts/connections?account=visa" }] }));
    render(Dashboard);
    await screen.findByTestId("balance-card");
    await vi.waitFor(() => expect(currentCount()).toBe(1));
    expect(screen.queryByRole("heading", { name: "Needs attention" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Dismiss / })).not.toBeInTheDocument();
  });
});

describe("Dashboard on a phone", () => {
  beforeEach(() => { viewport.phone = true; });

  it("leads with net worth, then the forecast, review, spending, coming up, cash flow and accounts in one column", async () => {
    serve(() => fc());
    render(Dashboard);
    await screen.findByTestId("balance-card");
    expect(cardTitles()).toEqual(["Net worth", "Cash forecast", "Spending", "Coming up", "Cash flow", "Accounts"]);
    expect(screen.getByTestId("dashboard").firstElementChild).toBe(screen.getByTestId("networth-card"));
  });

  it("lists the next four items coming up", async () => {
    const many = Array.from({ length: 8 }, (_, i) => ({ date: `2026-10-0${i + 1}`, name: `Bill ${i}`, amount: -10, kind: "recurring", key: `k${i}`, balance_after: 900 }));
    serve(() => fc({ events: many }));
    render(Dashboard);
    await screen.findByTestId("coming-up");
    expect(within(screen.getByTestId("coming-up")).getAllByText(/^Bill \d$/)).toHaveLength(4);
  });

  it("hands its forecast to the shell, so the header's count of what needs attention is the Dashboard's own", async () => {
    app.state = { ...app.state!, setup: { bank: true, primary: true, recurring: true, budgets: true, dismissed: true } };
    serve(() => fc({ warning_links: [{ text: "Visa: choose which account pays it in Accounts › Connections.", href: "#accounts/connections" }] }));
    const { unmount } = render(Dashboard);
    await vi.waitFor(() => expect(currentCount()).toBe(1));
    unmount();
    serve(() => fc());
    render(Dashboard);
    await screen.findByRole("heading", { level: 1, name: "Dashboard" });
    await vi.waitFor(() => expect(currentCount()).toBe(0));
    expect(screen.queryByRole("link", { name: /need.* attention/ })).not.toBeInTheDocument();
  });

  it("gives a row to what leaves a card out of the forecast, and none to a payment that is only left out", async () => {
    serve(() => fc({ warning_links: [
      { text: "Visa: choose which account pays it in Accounts › Connections.", href: "#accounts/connections", forecast: true, headline: "Visa isn’t in the forecast", why: "It has no paying account" },
      { text: "2 payments over $1,000 aren’t in the forecast.", href: "#recurring" }] }));
    render(Dashboard);
    const row = await screen.findByRole("link", { name: /Visa isn’t in the forecast/ });
    expect(row).toHaveAttribute("href", "/#accounts/connections");
    expect(row).toHaveTextContent("It has no paying account");
    expect(screen.queryByRole("link", { name: /2 payments over/ })).not.toBeInTheDocument();
  });

  it("has no setup checklist and no dismiss buttons", async () => {
    app.state = { ...app.state!, setup: { bank: true, primary: true, recurring: false, budgets: false, dismissed: false } };
    serve(() => fc());
    render(Dashboard);
    await screen.findByRole("heading", { level: 1, name: "Dashboard" });
    expect(screen.queryByText("Finish setting up")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Dismiss / })).not.toBeInTheDocument();
  });

  it("opens the forecast settings sheet from the account name", async () => {
    serve(() => fc());
    render(Dashboard);
    await userEvent.click(await screen.findByRole("button", { name: /^Forecast settings/ }));
    expect(await screen.findByLabelText("Default forecast length (days)")).toBeInTheDocument();
  });

  it("changes the length from the range picker, posting nothing", async () => {
    serve(() => fc());
    render(Dashboard);
    const pick = await screen.findByRole("combobox", { name: "Forecast range" });
    expect(pick).toHaveValue("90");
    expect(within(pick).getByRole("option", { name: "Next 3 months" })).toBeInTheDocument();
    vi.mocked(api).mockClear();
    await userEvent.selectOptions(pick, "180");
    await waitFor(() => expect(api).toHaveBeenCalledWith("/api/overview?days=180"));
    expect(vi.mocked(api).mock.calls.filter((c) => (c[1] as { method?: string } | undefined)?.method)).toHaveLength(0);
  });

  it("opens What the forecast counts from the info button", async () => {
    serve(() => fc());
    render(Dashboard);
    await openCounts();
    expect(await screen.findByRole("heading", { name: "What the forecast counts" })).toBeInTheDocument();
  });

  it("says On track, Tight or Heads up with the amount and when", async () => {
    serve(() => fc({ low: { date: "2026-10-01", balance: 300 }, total: [1000, 300] }));
    render(Dashboard);
    expect(await screen.findByText("Tight")).toBeInTheDocument();
    expect(screen.getByText(/gets down to \$300 tomorrow/)).toBeInTheDocument();
  });

  it("welcomes a phone with the checklist before a bank is connected", async () => {
    app.state = { ...app.state!, connected: false, setup: { bank: false, primary: false, recurring: false, budgets: false, dismissed: false } };
    serve(() => fc());
    render(Dashboard);
    expect(screen.getByText("Welcome to Runway")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Connect" })).toHaveAttribute("href", "#accounts/connections");
  });

  it("keeps a reopened setup review when it's left for Needs attention, and drops it for any other page", async () => {
    viewport.phone = false;
    serve(() => fc());
    for (const [page, sub, kept] of [["dashboard", "attention", true], ["budget", "", false], ["dashboard", "", false]] as const) {
      setupReview.open = true;
      const { unmount } = render(Dashboard);
      route.page = page; route.sub = sub;
      unmount();
      expect(setupReview.open, `${page}/${sub}`).toBe(kept);
    }
  });
});

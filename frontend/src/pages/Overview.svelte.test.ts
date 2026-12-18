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
import Overview from "./Overview.svelte";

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

const W1 = "Enter Visa’s latest statement so its payment is in the forecast.";
const W2 = "Amex: choose which account pays it in Settings.";
const alerts = (dismissed: string[] = []): Partial<OverviewData> => ({
  warnings: [W1, W2],
  warning_links: [{ text: W1, href: "#setup/accounts?account=visa" }, { text: W2, href: "#setup/accounts" }],
  dismissed_warnings: dismissed,
});

// "What the forecast counts" is a sheet: open it.
const openCounts = async () => userEvent.click(await screen.findByRole("button", { name: "What the forecast counts" }));

beforeEach(() => {
  vi.mocked(api).mockReset(); resetAttention();
  vi.mocked(toast).mockClear();
  vi.mocked(toast.error).mockClear();
  app.state = { connected: true, primary_account: "chk", horizon_days: 90, setup: { bank: true, primary: true, recurring: true, budgets: true, dismissed: false } };
});
afterEach(() => { cleanup(); forecastSheet.open = false; setupReview.open = false; route.page = "overview"; route.sub = ""; document.body.style.pointerEvents = ""; });

describe("Overview", () => {
  it("doesn't explain what the forecast counts", async () => {
    serve(() => fc());
    render(Overview);
    expect(await screen.findByRole("heading", { level: 1, name: "Overview" })).toBeInTheDocument();
    expect(screen.queryByText(/Includes 1 bill/)).not.toBeInTheDocument();
  });

  it("asks for the month's pace and budget once, for the spending tile and the Budgets list together", async () => {
    serve(() => fc());
    render(Overview);
    expect(await screen.findByRole("heading", { level: 1, name: "Overview" })).toBeInTheDocument();
    await waitFor(() => expect(api).toHaveBeenCalledWith("/api/networth"));
    const paths = vi.mocked(api).mock.calls.map((c) => String(c[0]));
    expect(paths.filter((p) => p === "/api/month_pace")).toHaveLength(1);
    expect(paths.filter((p) => p.startsWith("/api/budget?"))).toHaveLength(1);
  });

  it("links each warning to where it's put right", async () => {
    serve(() => fc({
      warnings: ["Enter Visa’s latest statement so its payment is in the forecast.", "Amex: choose which account pays it in Settings."],
      warning_links: [{ text: "Enter Visa’s latest statement so its payment is in the forecast.", href: "#setup/accounts?account=visa" },
        { text: "Amex: choose which account pays it in Settings.", href: "#setup/accounts" }],
    }));
    render(Overview);
    expect(await screen.findByRole("link", { name: /Enter Visa’s latest statement/ })).toHaveAttribute("href", "/#setup/accounts?account=visa");
    await userEvent.click(screen.getByRole("button", { name: "+1 more" }));
    expect(screen.getByRole("link", { name: /Amex: choose/ })).toHaveAttribute("href", "/#setup/accounts");
  });

  it("shows the first of several alerts and folds the rest into \"+N more\"", async () => {
    serve(() => fc(alerts()));
    render(Overview);
    expect(await screen.findByRole("link", { name: W1 })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: W2 })).not.toBeInTheDocument();
    const more = screen.getByRole("button", { name: "+1 more" });
    await userEvent.click(more);
    expect(screen.getByRole("link", { name: W2 })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /more$/ })).not.toBeInTheDocument();
  });

  it("shows a single alert with no \"more\"", async () => {
    serve(() => fc({ warnings: [W1], warning_links: [{ text: W1, href: "#setup/accounts" }] }));
    render(Overview);
    expect(await screen.findByRole("link", { name: W1 })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /more$/ })).not.toBeInTheDocument();
  });

  it("puts the next money in and the lowest point on a line under the chart", async () => {
    serve(() => fc({ events: [fc().events[0], { date: "2026-10-20", name: "Paycheck", amount: 2000, kind: "recurring", key: "p", balance_after: 2900 }] }));
    render(Overview);
    expect(await screen.findByText("Next money in")).toBeInTheDocument();
    expect(screen.getByText("Paycheck · Oct 20")).toBeInTheDocument();
    expect(screen.getByText("$2,000")).toBeInTheDocument();
    expect(screen.getByText("Lowest point")).toBeInTheDocument();
    expect(screen.getByText("On track")).toBeInTheDocument();
  });

  it("names the next paycheck even when the lowest point comes after it", async () => {
    serve(() => fc({ low: { date: "2026-11-10", balance: 500 }, events: [
      { date: "2026-10-20", name: "Paycheck", amount: 2000, kind: "recurring", key: "p", balance_after: 3000 },
      { date: "2026-11-10", name: "Rent", amount: -2500, kind: "recurring", key: "r", balance_after: 500 }] }));
    render(Overview);
    expect(await screen.findByText("Paycheck · Oct 20")).toBeInTheDocument();
    expect(screen.queryByText("Nothing scheduled")).not.toBeInTheDocument();
  });

  it("sends you to the forecast settings when there's no account to forecast", async () => {
    serve(() => fc({ accounts: [], total: [], events: [] }));
    render(Overview);
    expect(await screen.findByRole("link", { name: /No account to forecast yet/ })).toHaveAttribute("href", "/#dashboard?forecast");
  });

  it("opens What the forecast counts when no account is in the forecast (the server sends no low)", async () => {
    serve(() => fc({ accounts: [], total: [], events: [], low: null }));
    render(Overview);
    await openCounts();
    const sheet = await screen.findByRole("dialog", { name: "What the forecast counts" });
    expect(within(sheet).getByText(/^Balance today$/)).toBeInTheDocument();
    expect(within(sheet).queryByText(/Lowest on the way/)).not.toBeInTheDocument();
  });

  it("says how much of the balance is pending", async () => {
    serve(() => fc({ accounts: [{ ...fc().accounts[0], balance: 625, pending: -375 }] }));
    const { unmount } = render(Overview);
    expect(await screen.findByText("Balance as of today, including −$375.00 pending")).toBeInTheDocument();
    unmount();
    serve(() => fc());
    render(Overview);
    // with nothing pending and a balance from today, the date isn't said
    expect(await screen.findByText(/stays above/)).toBeInTheDocument();
    expect(screen.queryByText(/Balance as of/)).not.toBeInTheDocument();
  });

  it("says each figure once: no strip repeating the low, the end balance and the cards' total", async () => {
    serve(() => fc());
    render(Overview);
    expect(await screen.findByText(/stays above/)).toBeInTheDocument();
    expect(screen.getAllByText(/^Lowest point$/)).toHaveLength(1);   // the card's two facts say the low once; the sentence doesn't repeat it
    expect(screen.queryByText("Owed on cards")).not.toBeInTheDocument();
    expect(screen.queryByText(/^In 90\sdays$/)).not.toBeInTheDocument();
  });

  it("says nothing about the tightest moment when it's today, and points no link at one account", async () => {
    serve(() => fc({ low: { date: TODAY, balance: 1000 }, events: [],
      accounts: [fc().accounts[0], { ...fc().accounts[0], id: "sav", name: "Savings", kind: "savings" }] }));
    render(Overview);
    expect(await screen.findByText(/stays above/)).toBeInTheDocument();
    expect(screen.queryByText(/tightest/)).not.toBeInTheDocument();
    expect(screen.getByText("2 accounts combined")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "choose one account" })).not.toBeInTheDocument();
  });

  it("draws one line, with no budget line or on-budget figures beside the balances", async () => {
    serve(() => fc({ events: [{ date: "2026-10-01", account_id: "chk", name: "Rent", amount: -200, kind: "recurring", key: "r", balance_after: 800 }],
      budget: { monthly: 500, used: [{ category: "Groceries", amount: 500, account_id: "chk", account: "Checking", chosen: true }], skipped: [] } }));
    render(Overview);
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
    render(Overview);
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
    expect(within(sheet).getByRole("link", { name: "Enter one" })).toHaveAttribute("href", "#setup/accounts?account=amex");
    expect(within(sheet).queryByText(/paying account/)).not.toBeInTheDocument();
    // every scheduled item, behind a disclosure
    await userEvent.click(within(sheet).getByText("See each scheduled item"));
    expect(within(sheet).getByText(/Visa statement/)).toHaveTextContent(/Visa statement\s*· estimate/);
  });

  it("names the cards the forecast leaves out: one without a paying account, or several without a statement", async () => {
    serve(() => fc({ cards_without_payer: [{ id: "visa", name: "Visa" }] }));
    render(Overview);
    await openCounts();
    let sheet = await screen.findByRole("dialog", { name: "What the forecast counts" });
    expect(within(sheet).getByText(/Visa: not in the forecast until it has a paying account\./)).toBeInTheDocument();
    expect(within(sheet).getByRole("link", { name: "Choose one" })).toHaveAttribute("href", "#setup/accounts");
    expect(within(sheet).queryByText(/a statement/)).not.toBeInTheDocument();
    cleanup();
    serve(() => fc({
      unlinked_cards: [{ id: "amex", name: "Amex" }, { id: "disc", name: "Discover" }] as OverviewData["unlinked_cards"],
      cards_without_payer: [{ id: "visa", name: "Visa" }, { id: "mc", name: "Mastercard" }],
    }));
    render(Overview);
    await openCounts();
    sheet = await screen.findByRole("dialog", { name: "What the forecast counts" });
    expect(within(sheet).getByText(/Amex, Discover: not in the forecast until each has a statement\./)).toBeInTheDocument();
    expect(within(sheet).getByRole("link", { name: "Enter one" })).toHaveAttribute("href", "#setup/accounts");
    expect(within(sheet).getByText(/Visa, Mastercard: not in the forecast until each has a paying account\./)).toBeInTheDocument();
  });

  it("says what the parts don't explain, so the lines still add up", async () => {
    serve(() => fc({ total: [1000, 880] }));   // Rent is −100, the last balance 880
    render(Overview);
    await openCounts();
    expect((await screen.findByText("Other adjustments")).closest("div")).toHaveTextContent("−$20.00");
  });

  it("offers the full schedule from Coming up's heading, and fewer again", async () => {
    const many = Array.from({ length: 8 }, (_, i) => ({ date: `2026-10-0${i + 1}`, name: `Bill ${i}`, amount: -10, kind: "recurring", key: `k${i}`, balance_after: 900 }));
    serve(() => fc({ events: many }));
    render(Overview);
    await userEvent.click(await screen.findByRole("button", { name: "Full schedule, all 8" }));
    expect(screen.getAllByText(/^Bill \d$/)).toHaveLength(8);
    expect(screen.queryByRole("button", { name: /Full schedule/ })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Show fewer" }));
    expect(screen.getAllByText(/^Bill \d$/)).toHaveLength(6);
  });

  it("points to Budget when there are no budgets for the forecast to spend", async () => {
    serve(() => fc({ budget: null }));
    render(Overview);
    await openCounts();
    expect(await screen.findByRole("link", { name: "set budgets" })).toHaveAttribute("href", "#budget");
  });

  it("says why a budget on a card paid from outside the forecast is left out", async () => {
    serve(() => fc({ budget: { monthly: 0, used: [],
      skipped: [{ category: "Groceries", reason: "its card isn't paid from a forecast account" }] } }));
    render(Overview);
    await openCounts();
    expect(await screen.findByText(/Left out: Groceries, whose card isn't paid from a forecast account\./)).toBeInTheDocument();
  });

  it("rounds a low the balance stays above down, and says a negative low to the cent", async () => {
    vi.mocked(api).mockImplementation(async (path: string) => {
      if (path === "/api/overview?days=90") return forecast(90, 4820.55) as never;
      return new Promise(() => {}) as never;
    });
    const { unmount } = render(Overview);
    expect(await screen.findByText(/stays above \$4,820 for 90\sdays/)).toBeInTheDocument();
    unmount();
    vi.mocked(api).mockImplementation(async (path: string) => {
      if (path === "/api/overview?days=90") return forecast(90, -12.2) as never;
      return new Promise(() => {}) as never;
    });
    render(Overview);
    expect(await screen.findByText(/dips to -\$12\.20 today/)).toBeInTheDocument();
  });

  it("keeps the forecast on screen while another length loads", async () => {
    let answer: (fc: OverviewData) => void = () => {};
    vi.mocked(api).mockImplementation(async (path: string) => {
      if (path === "/api/overview?days=90") return forecast(90, 1000) as never;
      if (path === "/api/overview?days=30") return new Promise((r) => { answer = r as typeof answer; }) as never;
      return new Promise(() => {}) as never;
    });
    render(Overview);
    expect(await screen.findByText(/stays above \$1,000 for 90\sdays/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("radio", { name: "1M" }));
    expect(api).toHaveBeenCalledWith("/api/overview?days=30");
    expect(screen.getByText(/stays above \$1,000 for 90\sdays/)).toBeInTheDocument();
    expect(document.querySelector("[aria-busy=true]")).toBeNull();

    answer(forecast(30, 2000));
    expect(await screen.findByText(/stays above \$2,000 for 30\sdays/)).toBeInTheDocument();
  });

  it("puts an alert away, with an Undo that brings it back", async () => {
    serve(() => fc(alerts()));
    render(Overview);
    await userEvent.click(await screen.findByRole("button", { name: `Dismiss ${W1}` }));
    await waitFor(() => expect(screen.queryByRole("link", { name: W1 })).not.toBeInTheDocument());
    expect(api).toHaveBeenLastCalledWith("/api/settings", { method: "POST", body: { overview_warnings_dismissed: [W1] } });
    expect(screen.getByRole("link", { name: W2 })).toBeInTheDocument();
    expect(toast).toHaveBeenLastCalledWith("Alert dismissed", expect.objectContaining({ action: expect.objectContaining({ label: "Undo" }) }));

    const opts = vi.mocked(toast).mock.calls.at(-1)![1] as unknown as { action: { onClick: () => Promise<void> } };
    await opts.action.onClick();
    await waitFor(() => expect(screen.getByRole("link", { name: W1 })).toBeInTheDocument());
    expect(api).toHaveBeenLastCalledWith("/api/settings", { method: "POST", body: { overview_warnings_dismissed: [] } });
    expect(toast).toHaveBeenLastCalledWith("Undone", undefined);
  });

  it("shows an alert put away earlier, and puts it away again", async () => {
    serve(() => fc(alerts([W1])));
    render(Overview);
    expect(await screen.findByRole("link", { name: W2 })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: W1 })).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Show dismissed" }));
    expect(await screen.findByRole("button", { name: `Show again ${W1}` })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Hide dismissed" })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Hide dismissed" }));
    await waitFor(() => expect(screen.queryByRole("link", { name: W1 })).not.toBeInTheDocument());
    expect(screen.getByRole("link", { name: W2 })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Show dismissed" }));
    await userEvent.click(await screen.findByRole("button", { name: `Show again ${W1}` }));
    await waitFor(() => expect(screen.getByRole("button", { name: `Dismiss ${W1}` })).toBeInTheDocument());
    expect(api).toHaveBeenLastCalledWith("/api/settings", { method: "POST", body: { overview_warnings_dismissed: [] } });
    expect(screen.queryByRole("button", { name: "Hide dismissed" })).not.toBeInTheDocument();
  });

  it("keeps a way back when every alert is put away", async () => {
    serve(() => fc({ warnings: [W1], warning_links: [{ text: W1, href: "#setup/accounts?account=visa" }] }));
    render(Overview);
    await userEvent.click(await screen.findByRole("button", { name: `Dismiss ${W1}` }));
    await waitFor(() => expect(screen.queryByRole("link", { name: W1 })).not.toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Show dismissed" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Needs attention" })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Show dismissed" }));
    expect(await screen.findByRole("button", { name: `Show again ${W1}` })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Show dismissed" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Hide dismissed" })).toBeInTheDocument();
  });

  it("brings an alert back when its message has changed", async () => {
    serve(() => fc(alerts([W1])));
    render(Overview);
    expect(await screen.findByRole("link", { name: W2 })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: W1 })).not.toBeInTheDocument();

    const changed = "Enter Visa’s latest statement before the payment is due.";
    serve(() => fc({ ...alerts([W1]), warnings: [changed, W2],
      warning_links: [{ text: changed, href: "#setup/accounts?account=visa" }, { text: W2, href: "#setup/accounts" }] }));
    // a different length from the one the earlier test left (the horizon outlives a render), so it reloads
    await userEvent.click(screen.getByRole("radio", { name: "2M" }));
    expect(await screen.findByRole("link", { name: changed })).toBeInTheDocument();
  });

  it("leaves an alert up when putting it away couldn't be saved", async () => {
    vi.mocked(api).mockImplementation(async (path: string, opts?: { method?: string }) => {
      if (opts?.method) throw new Error("Network is down");
      if (path.startsWith("/api/overview")) return fc(alerts()) as never;
      return new Promise(() => {}) as never;
    });
    render(Overview);
    await userEvent.click(await screen.findByRole("button", { name: `Dismiss ${W1}` }));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Network is down"));
    expect(screen.getByRole("link", { name: W1 })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: `Dismiss ${W1}` })).toBeInTheDocument();
    expect(toast).not.toHaveBeenCalledWith("Alert dismissed", expect.anything());
  });

  it("keeps only the most recent 50 put away, so the server never refuses one", async () => {
    const old = Array.from({ length: 50 }, (_, i) => `An alert from before, number ${i}`);
    serve(() => fc(alerts(old)));
    render(Overview);
    await userEvent.click(await screen.findByRole("button", { name: `Dismiss ${W1}` }));
    await waitFor(() => expect(api).toHaveBeenLastCalledWith("/api/settings", { method: "POST", body: { overview_warnings_dismissed: [...old.slice(1), W1] } }));
  });

  it("puts away a forecast warning, not the no-account alert", async () => {
    serve(() => fc({ ...alerts(), accounts: [], total: [], events: [] }));
    render(Overview);
    expect(await screen.findByRole("link", { name: W1 })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "+2 more" }));
    expect(screen.getByRole("link", { name: /No account to forecast yet/ })).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /^Dismiss / })).toHaveLength(2);
    await userEvent.click(screen.getByRole("button", { name: `Dismiss ${W1}` }));
    await waitFor(() => expect(screen.queryByRole("link", { name: W1 })).not.toBeInTheDocument());
    expect(screen.getByRole("link", { name: /No account to forecast yet/ })).toBeInTheDocument();
  });
});

describe("Overview on a phone", () => {
  afterEach(() => { cleanup(); viewport.phone = false; });

  it("hands its forecast to the shell, so the header's count of what needs attention is the Dashboard's own", async () => {
    viewport.phone = true;
    app.state = { ...app.state!, setup: { bank: true, primary: true, recurring: true, budgets: true, dismissed: true } };
    serve(() => fc({ warning_links: [{ text: "Visa: choose which account pays it in Settings.", href: "#setup/accounts" }] }));
    const { unmount } = render(Overview);
    await vi.waitFor(() => expect(currentCount()).toBe(1));
    unmount();
    serve(() => fc());
    render(Overview);
    await screen.findByRole("heading", { level: 1, name: "Dashboard" });
    await vi.waitFor(() => expect(currentCount()).toBe(0));
    expect(screen.queryByRole("link", { name: /need.* attention/ })).not.toBeInTheDocument();
  });

  it("gives a row to what leaves a card out of the forecast, and none to a payment that is only left out", async () => {
    viewport.phone = true;
    serve(() => fc({ warning_links: [
      { text: "Visa: choose which account pays it in Settings.", href: "#setup/accounts", forecast: true, headline: "Visa isn’t in the forecast", why: "It has no paying account" },
      { text: "2 payments over $1,000 aren’t in the forecast.", href: "#recurring" }] }));
    render(Overview);
    const row = await screen.findByRole("link", { name: /Visa isn’t in the forecast/ });
    expect(row).toHaveAttribute("href", "/#setup/accounts");
    expect(row).toHaveTextContent("It has no paying account");
    expect(screen.queryByRole("link", { name: /2 payments over/ })).not.toBeInTheDocument();
  });

  it("has no Budgets, no setup checklist and no dismiss buttons", async () => {
    viewport.phone = true;
    app.state = { ...app.state!, setup: { bank: true, primary: true, recurring: false, budgets: false, dismissed: false } };
    serve(() => fc(alerts()));
    render(Overview);
    await screen.findByRole("heading", { level: 1, name: "Dashboard" });
    expect(screen.queryByRole("heading", { name: "Budgets" })).not.toBeInTheDocument();
    expect(screen.queryByText("Finish setting up")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Dismiss / })).not.toBeInTheDocument();
  });

  it("opens the forecast settings sheet from the account name", async () => {
    viewport.phone = true;
    serve(() => fc());
    render(Overview);
    await userEvent.click(await screen.findByRole("button", { name: /^Forecast settings/ }));
    expect(await screen.findByLabelText("Default forecast length (days)")).toBeInTheDocument();
  });

  it("changes the length from the range picker, posting nothing", async () => {
    viewport.phone = true;
    overviewMemory.horizon = null; overviewMemory.last = null;
    serve(() => fc());
    render(Overview);
    const pick = await screen.findByRole("combobox", { name: "Forecast range" });
    expect(pick).toHaveValue("90");
    vi.mocked(api).mockClear();
    await userEvent.selectOptions(pick, "180");
    await waitFor(() => expect(api).toHaveBeenCalledWith("/api/overview?days=180"));
    expect(vi.mocked(api).mock.calls.filter((c) => (c[1] as { method?: string } | undefined)?.method)).toHaveLength(0);
  });

  it("opens What the forecast counts from the info button", async () => {
    viewport.phone = true;
    serve(() => fc());
    render(Overview);
    await openCounts();
    expect(await screen.findByRole("heading", { name: "What the forecast counts" })).toBeInTheDocument();
  });

  it("says On track, Tight or Heads up with the amount and when", async () => {
    viewport.phone = true;
    serve(() => fc({ low: { date: "2026-10-01", balance: 300 }, total: [1000, 300] }));
    render(Overview);
    expect(await screen.findByText("Tight")).toBeInTheDocument();
    expect(screen.getByText(/gets down to \$300 tomorrow/)).toBeInTheDocument();
  });

  it("welcomes a phone with the checklist before a bank is connected", async () => {
    viewport.phone = true;
    app.state = { ...app.state!, connected: false, setup: { bank: false, primary: false, recurring: false, budgets: false, dismissed: false } };
    serve(() => fc());
    render(Overview);
    expect(screen.getByText("Welcome to Runway")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Connect" })).toHaveAttribute("href", "#setup/connections");
  });

  it("keeps a reopened setup review when it's left for Needs attention, and drops it for any other page", async () => {
    serve(() => fc());
    for (const [page, sub, kept] of [["dashboard", "attention", true], ["budget", "", false], ["dashboard", "", false]] as const) {
      setupReview.open = true;
      const { unmount } = render(Overview);
      route.page = page; route.sub = sub;
      unmount();
      expect(setupReview.open, `${page}/${sub}`).toBe(kept);
    }
  });
});

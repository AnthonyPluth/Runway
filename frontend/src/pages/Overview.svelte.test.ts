// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", async (orig) => ({ ...(await orig()), api: vi.fn(), newPage: vi.fn() }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));

import { api } from "$lib/api";
import { app } from "$lib/app.svelte";
import { viewport } from "$lib/phone.svelte";
import { forecastSheet } from "$lib/components/overview/forecastSheet.svelte";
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

// The forecast's warnings wait behind the header's pill: open them.
const openAlerts = async () => userEvent.click(await screen.findByRole("button", { name: /needs? attention$/ }));

beforeEach(() => {
  vi.mocked(api).mockReset();
  vi.mocked(toast).mockClear();
  vi.mocked(toast.error).mockClear();
  app.state = { connected: true, primary_account: "chk", horizon_days: 90, setup: { bank: true, primary: true, recurring: true, budgets: true, dismissed: false } };
});
afterEach(() => { cleanup(); forecastSheet.open = false; document.body.style.pointerEvents = ""; });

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
    await openAlerts();
    expect(screen.getByRole("link", { name: /Enter Visa’s latest statement/ })).toHaveAttribute("href", "/#setup/accounts?account=visa");
    expect(screen.getByRole("link", { name: /Amex: choose/ })).toHaveAttribute("href", "/#setup/accounts");
  });

  it("folds the forecast's warnings into one pill, which opens and closes them", async () => {
    serve(() => fc(alerts()));
    render(Overview);
    const pill = await screen.findByRole("button", { name: /^2\s*things need attention$/ });
    expect(pill).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("link", { name: W1 })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Needs attention" })).not.toBeInTheDocument();
    await userEvent.click(pill);
    expect(pill).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("link", { name: W1 })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: W2 })).toBeInTheDocument();
    await userEvent.click(pill);
    expect(screen.queryByRole("link", { name: W1 })).not.toBeInTheDocument();
  });

  it("counts a single warning as one thing, and has no pill with none", async () => {
    serve(() => fc({ warnings: [W1], warning_links: [{ text: W1, href: "#setup/accounts" }] }));
    const { unmount } = render(Overview);
    await userEvent.click(await screen.findByRole("button", { name: /^1\s*thing needs attention$/ }));
    expect(screen.getByRole("link", { name: W1 })).toBeInTheDocument();
    unmount();
    serve(() => fc());
    render(Overview);
    expect(await screen.findByText(/stays above/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /attention$/ })).not.toBeInTheDocument();
  });

  it("counts a payment that didn't show up in the pill, and lists it once opened", async () => {
    serve(() => fc({ ...alerts(), missed: [{ key: "rec:1:2026-09-28", recurring_id: 1, name: "Rent", date: "2026-09-28", amount: -100 }] as OverviewData["missed"] }));
    render(Overview);
    const pill = await screen.findByRole("button", { name: /^3\s*things need attention$/ });
    expect(screen.queryByRole("button", { name: /Skip this one/ })).not.toBeInTheDocument();
    await userEvent.click(pill);
    expect(screen.getByRole("button", { name: /Skip this one/ })).toBeInTheDocument();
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
    expect(await screen.findByRole("link", { name: /No account to forecast yet/ })).toHaveAttribute("href", "/#overview?forecast");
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
    expect(await screen.findByText(/Recurring bills and income, plus \$500 a month of budgeted spending/)).toBeInTheDocument();
    expect(screen.queryByText("If you stick to your budget")).not.toBeInTheDocument();
    expect(screen.queryByText(/on budget/)).not.toBeInTheDocument();
    expect(screen.queryByText("Day by day")).not.toBeInTheDocument();
  });

  it("points to Budget when there are no budgets for the forecast to spend", async () => {
    serve(() => fc({ budget: null }));
    render(Overview);
    expect(await screen.findByRole("link", { name: "set budgets" })).toHaveAttribute("href", "#budget");
  });

  it("says why a budget on a card paid from outside the forecast is left out", async () => {
    serve(() => fc({ budget: { monthly: 0, used: [],
      skipped: [{ category: "Groceries", reason: "its card isn't paid from a forecast account" }] } }));
    render(Overview);
    expect(await screen.findByTitle(/Left out: Groceries, whose card isn't paid from a forecast account\./)).toBeInTheDocument();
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
    await openAlerts();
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
    await openAlerts();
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
    await openAlerts();
    await userEvent.click(await screen.findByRole("button", { name: `Dismiss ${W1}` }));
    await waitFor(() => expect(screen.queryByRole("link", { name: W1 })).not.toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Show dismissed" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Needs attention" })).not.toBeInTheDocument();   // nothing left to list

    await userEvent.click(screen.getByRole("button", { name: "Show dismissed" }));
    expect(screen.getByRole("heading", { name: "Needs attention" })).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: `Show again ${W1}` })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Show dismissed" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Hide dismissed" })).toBeInTheDocument();
  });

  it("brings an alert back when its message has changed", async () => {
    serve(() => fc(alerts([W1])));
    render(Overview);
    await openAlerts();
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
    await openAlerts();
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
    await openAlerts();
    await userEvent.click(await screen.findByRole("button", { name: `Dismiss ${W1}` }));
    await waitFor(() => expect(api).toHaveBeenLastCalledWith("/api/settings", { method: "POST", body: { overview_warnings_dismissed: [...old.slice(1), W1] } }));
  });

  it("puts away a forecast warning, not the no-account alert", async () => {
    serve(() => fc({ ...alerts(), accounts: [], total: [], events: [] }));
    render(Overview);
    expect(await screen.findByRole("link", { name: /No account to forecast yet/ })).toBeInTheDocument();
    await openAlerts();
    expect(screen.getByRole("link", { name: W1 })).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /^Dismiss / })).toHaveLength(2);
    await userEvent.click(screen.getByRole("button", { name: `Dismiss ${W1}` }));
    await waitFor(() => expect(screen.queryByRole("link", { name: W1 })).not.toBeInTheDocument());
    expect(screen.getByRole("link", { name: /No account to forecast yet/ })).toBeInTheDocument();
  });
});

describe("Overview on a phone", () => {
  afterEach(() => { cleanup(); viewport.phone = false; });

  it("links the no-account alert to the forecast settings", async () => {
    viewport.phone = true;
    serve(() => fc({ accounts: [], total: [], events: [] }));
    render(Overview);
    expect(await screen.findByRole("link", { name: /No account to forecast/ })).toHaveAttribute("href", "/#overview?forecast");
    expect(screen.queryByText(/Open Runway on a computer/)).not.toBeInTheDocument();
  });

  it("links alerts to their Settings fix", async () => {
    viewport.phone = true;
    serve(() => fc({ warning_links: [{ text: "Visa: choose which account pays it in Settings.", href: "#setup/accounts" },
      { text: "2 payments over $1,000 aren’t in the forecast.", href: "#recurring" }] }));
    render(Overview);
    await openAlerts();
    expect(screen.getByRole("link", { name: /Visa: choose which account/ })).toHaveAttribute("href", "/#setup/accounts");
    expect(screen.getByRole("link", { name: /2 payments over/ })).toHaveAttribute("href", "/#recurring");
    expect(screen.queryByText(/Open Runway on a computer/)).not.toBeInTheDocument();
  });

  it("opens the forecast settings sheet from the account name", async () => {
    viewport.phone = true;
    serve(() => fc());
    render(Overview);
    await userEvent.click(await screen.findByRole("button", { name: /^Forecast settings/ }));
    expect(await screen.findByLabelText("Default forecast length (days)")).toBeInTheDocument();
  });

  it("shows the setup checklist while steps are left", async () => {
    viewport.phone = true;
    app.state = { ...app.state!, setup: { bank: true, primary: true, recurring: false, budgets: false, dismissed: false } };
    serve(() => fc());
    render(Overview);
    expect(await screen.findByText("Finish setting up")).toBeInTheDocument();
  });

  it("ends setup in a review of the forecast once all four steps are done, and Finish setup puts it away", async () => {
    viewport.phone = true;
    serve(() => fc());
    render(Overview);
    await userEvent.click(await screen.findByRole("button", { name: "Review your forecast" }));
    expect(await screen.findByRole("heading", { name: "Review your forecast" })).toBeInTheDocument();
    expect(screen.getByText("No income scheduled")).toBeInTheDocument();
    expect(screen.getByText("Rent, Oct 1 · $100.00")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Finish setup" }));
    expect(api).toHaveBeenCalledWith("/api/settings", { method: "POST", body: { setup_dismissed: true } });
  });

  it("welcomes a phone with the checklist before a bank is connected", async () => {
    viewport.phone = true;
    app.state = { ...app.state!, connected: false, setup: { bank: false, primary: false, recurring: false, budgets: false, dismissed: false } };
    serve(() => fc());
    render(Overview);
    expect(screen.getByText("Welcome to Runway")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Connect" })).toHaveAttribute("href", "#setup/connections");
  });
});

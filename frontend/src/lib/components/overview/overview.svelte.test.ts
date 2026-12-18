// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", async (orig) => ({ ...(await orig()), api: vi.fn().mockResolvedValue({}) }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));

import { api } from "$lib/api";
import { app } from "$lib/app.svelte";
import type { Overview as OverviewData } from "$lib/types";
import { toast } from "svelte-sonner";
import { forecastSheet, setupReview } from "./forecastSheet.svelte";
import SetupChecklist from "./SetupChecklist.svelte";

beforeEach(() => { vi.mocked(api).mockClear(); vi.mocked(toast.error).mockClear(); });
afterEach(() => { app.state = null; forecastSheet.open = false; setupReview.open = false; vi.useRealTimers(); });

describe("SetupChecklist", () => {
  const setup = (s: Partial<NonNullable<typeof app.state>["setup"]> = {}) => {
    app.state = { connected: false, setup: { bank: false, primary: false, recurring: false, budgets: false, dismissed: false, ...s } };
  };

  it("lists four steps with the first one to do highlighted", () => {
    setup();
    render(SetupChecklist);
    expect(screen.getAllByRole("listitem")).toHaveLength(4);
    expect(screen.getByRole("progressbar", { name: "Setup progress" })).toHaveAttribute("aria-valuenow", "0");
    expect(screen.getByText("0 of 4 done")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Connect" })).toHaveAttribute("href", "#accounts/connections");
  });

  it("ticks off finished steps and stops describing them", () => {
    setup({ bank: true, primary: true });
    render(SetupChecklist);
    expect(screen.getByText("2 of 4 done")).toBeInTheDocument();
    expect(screen.getAllByLabelText("Done")).toHaveLength(2);
    expect(screen.queryByRole("link", { name: "Connect" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Add" })).toHaveAttribute("href", "#recurring");
    expect(screen.getByRole("link", { name: "Budget" })).toHaveAttribute("href", "#budget");
  });

  it("chooses the forecast account in the forecast settings, right there on Overview", async () => {
    setup({ bank: true });
    render(SetupChecklist);
    expect(screen.queryByRole("link", { name: "Choose" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Choose" }));
    expect(forecastSheet.open).toBe(true);
  });

  it("greys out every step after the first until a bank is connected, on the welcome screen", () => {
    setup();
    render(SetupChecklist, { welcome: true });
    expect(screen.getByRole("link", { name: "Connect" })).toHaveAttribute("href", "#accounts/connections");
    for (const name of ["Choose", "Add", "Budget"]) {
      const button = screen.getByRole("button", { name });
      expect(button).toBeDisabled();
      expect(button).toHaveAccessibleDescription("after your bank connects");
      expect(button.closest("li")).toHaveClass("opacity-50");
    }
    expect(screen.queryByRole("link", { name: "Add" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Budget" })).toBeNull();
  });

  it("says what each step means on a short line under it, until it's done", () => {
    setup({ bank: true });
    render(SetupChecklist);
    expect(screen.getByText("Choose your forecast account").nextElementSibling).toHaveTextContent("Where your pay lands and bills come out");
    expect(screen.getByText("Connect a bank").nextElementSibling).toBeNull();
    expect(screen.getByText("Connect a bank")).not.toHaveAttribute("title");
  });

  it("points at Accounts › Connections while accounts from Plaid wait for a decision", () => {
    app.state = { connected: true, plaid_undecided: 2, setup: { bank: true, primary: false, recurring: false, budgets: false, dismissed: false } };
    render(SetupChecklist);
    expect(screen.getByText("Choose your forecast account").nextElementSibling).toHaveTextContent("First add the 2 new accounts from Plaid in Accounts › Connections");
    expect(screen.getByRole("link", { name: "Review" })).toHaveAttribute("href", "#accounts/connections");
    expect(screen.queryByRole("button", { name: "Choose" })).toBeNull();
  });

  it("points the first step at them too when Plaid is connected but nothing is added yet", () => {
    app.state = { connected: true, plaid_undecided: 1, setup: { bank: false, primary: false, recurring: false, budgets: false, dismissed: false } };
    render(SetupChecklist);
    expect(screen.getByText("Connect a bank").nextElementSibling).toHaveTextContent("Add the 1 account Plaid found in Accounts › Connections");
    expect(screen.getByRole("link", { name: "Review" })).toHaveAttribute("href", "#accounts/connections");
    expect(screen.getByRole("button", { name: "Add" })).toHaveAccessibleDescription("after you add an account");
  });

  it("welcomes a new user on its own, without a Dismiss button", () => {
    setup();
    render(SetupChecklist, { welcome: true });
    expect(screen.getByText("Welcome to Runway")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Dismiss" })).not.toBeInTheDocument();
  });

  it("can be put away, remembering that on the server, with Undo", async () => {
    setup({ bank: true });
    vi.mocked(api).mockResolvedValue({});
    vi.mocked(toast).mockClear();
    render(SetupChecklist);
    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(api).toHaveBeenCalledWith("/api/settings", { method: "POST", body: { setup_dismissed: true } });
    expect(api).toHaveBeenCalledWith("/api/state", { keep: true });
    const [message, opts] = vi.mocked(toast).mock.calls.at(-1) as [string, { action: { label: string; onClick: () => Promise<void> } }];
    expect(message).toBe("Setup checklist dismissed");
    expect(opts.action.label).toBe("Undo");
    await opts.action.onClick();
    expect(api).toHaveBeenCalledWith("/api/settings", { method: "POST", body: { setup_dismissed: false } });
  });

  it("shows the error when dismissing fails", async () => {
    setup();
    vi.mocked(api).mockRejectedValueOnce(new Error("Nope"));
    render(SetupChecklist);
    vi.mocked(toast).mockClear();
    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(toast.error).toHaveBeenCalledWith("Nope");
    expect(toast).not.toHaveBeenCalled();
  });
});

describe("SetupChecklist final review", () => {
  const done = { bank: true, primary: true, recurring: true, budgets: true, dismissed: false };
  const forecast = (extra: Partial<OverviewData> = {}): OverviewData => ({
    today: "2026-09-30", dates: ["2026-09-30"], total: [1000], low: { date: "2026-09-30", balance: 1000 },
    accounts: [{ id: "chk", name: "Everyday Checking", kind: "checking", balance: 1000 }],
    events: [
      { date: "2026-10-01", name: "Rent", amount: -1200, kind: "recurring", key: "r1" },
      { date: "2026-10-05", name: "Paycheck", amount: 2000, kind: "recurring", key: "r2" },
    ],
    cards: [], unlinked_cards: [], warnings: [], warning_links: [],
    budget: { monthly: 450, used: [{ category: "Groceries", amount: 450, account_id: "chk", account: "Checking", chosen: false }], skipped: [] },
    ...extra,
  });
  const finishing = async (props = {}, expand = true) => {
    app.state = { connected: true, setup: done };
    render(SetupChecklist, props);
    if (expand) await userEvent.click(screen.getByRole("button", { name: "Review your forecast" }));
  };

  it("collapses to one row when all four steps are done, expands in place and collapses again", async () => {
    await finishing({ fc: forecast() }, false);
    expect(screen.getByText("Set up · 4 of 4 done")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Dismiss" })).toBeInTheDocument();
    expect(screen.queryByText("Finish setting up")).toBeNull();
    expect(screen.queryByRole("link", { name: "Edit income" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Finish setup" })).toBeNull();
    expect(screen.getByRole("button", { name: "Review your forecast" })).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(screen.getByRole("button", { name: "Review your forecast" }));
    expect(screen.getByRole("button", { name: "Collapse setup" })).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("heading", { name: "Review your forecast" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Edit income" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Finish setup" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Collapse setup" }));
    expect(screen.getByText("Set up · 4 of 4 done")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Edit income" })).toBeNull();
  });

  it("opens in full when brought back from the forecast settings", () => {
    app.state = { connected: true, setup: { ...done, dismissed: true } };
    setupReview.open = true;
    render(SetupChecklist, { fc: forecast() });
    expect(screen.getByRole("link", { name: "Edit income" })).toBeInTheDocument();
    expect(screen.queryByText("Set up · 4 of 4 done")).toBeNull();
  });

  it("keeps the full card with three steps done", () => {
    app.state = { connected: true, setup: { ...done, budgets: false } };
    render(SetupChecklist, { fc: forecast() });
    expect(screen.getByText("Finish setting up")).toBeInTheDocument();
    expect(screen.getByText("3 of 4 done")).toBeInTheDocument();
    expect(screen.queryByText(/Set up · /)).toBeNull();
    expect(screen.queryByRole("button", { name: "Collapse setup" })).toBeNull();
  });

  it("shows the review once all four steps are done, with what the forecast uses and an Edit link for each", async () => {
    await finishing({ fc: forecast() });
    expect(screen.getByRole("heading", { name: "Review your forecast" })).toBeInTheDocument();
    expect(screen.getByText("4 of 4 done")).toBeInTheDocument();
    expect(screen.getByText("Everyday Checking")).toBeInTheDocument();
    expect(screen.getByText(/Paycheck, Oct 5/)).toBeInTheDocument();
    expect(screen.getByText("1 bill coming up")).toBeInTheDocument();
    expect(screen.getByText(/Rent, Oct 1/)).toBeInTheDocument();
    expect(screen.getByText("No card payments need attention")).toBeInTheDocument();
    expect(screen.getByText(/1 budget in the forecast, \$450\.00 a month/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Edit income" })).toHaveAttribute("href", "#recurring");
    expect(screen.getByRole("link", { name: "Edit bills" })).toHaveAttribute("href", "#recurring");
    expect(screen.getByRole("link", { name: "Edit card payments" })).toHaveAttribute("href", "#accounts/connections");
    expect(screen.getByRole("link", { name: "Edit budgets" })).toHaveAttribute("href", "#budget");
    await userEvent.click(screen.getByRole("button", { name: "Edit forecast account" }));
    expect(forecastSheet.open).toBe(true);
    expect(screen.queryByText(/safe|complete/i)).toBeNull();
  });

  it("does not show it while a step is still to do", () => {
    app.state = { connected: true, setup: { ...done, budgets: false } };
    render(SetupChecklist, { fc: forecast() });
    expect(screen.queryByRole("heading", { name: "Review your forecast" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Finish setup" })).toBeNull();
  });

  it("says specifically what is missing", async () => {
    await finishing({ fc: forecast({ accounts: [], events: [], budget: null, warning_links: [{ text: "Visa: choose which account pays it in Accounts › Connections.", href: "#accounts/connections" }] }) });
    expect(screen.getByText("No forecast account chosen")).toBeInTheDocument();
    expect(screen.getByText("No income scheduled")).toBeInTheDocument();
    expect(screen.getByText("No bills scheduled")).toBeInTheDocument();
    expect(screen.getByText("Visa: choose which account pays it in Accounts › Connections.")).toBeInTheDocument();
    expect(screen.getByText("No budgets in the forecast")).toBeInTheDocument();
  });

  it("says when the forecast is loading, or couldn't load, and tries again", async () => {
    const onretry = vi.fn();
    await finishing({ fc: null });
    expect(screen.getByText("Loading your forecast…")).toBeInTheDocument();
    cleanup();
    await finishing({ fc: null, fcError: new Error("Offline"), onretry });
    expect(screen.getByRole("alert")).toHaveTextContent("Couldn’t load your forecast: Offline");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(onretry).toHaveBeenCalled();
  });

  it("finishes with omissions, saves first, then brings the forecast into view, with Undo", async () => {
    const onfinish = vi.fn();
    vi.mocked(api).mockResolvedValue({});
    vi.mocked(toast).mockClear();
    await finishing({ fc: forecast({ events: [], budget: null }), onfinish });
    await userEvent.click(screen.getByRole("button", { name: "Finish setup" }));
    expect(api).toHaveBeenCalledWith("/api/settings", { method: "POST", body: { setup_dismissed: true } });
    expect(onfinish).toHaveBeenCalledOnce();
    const [message, opts] = vi.mocked(toast).mock.calls.at(-1) as [string, { action: { label: string; onClick: () => Promise<void> } }];
    expect(message).toBe("Setup checklist dismissed");
    await opts.action.onClick();
    expect(api).toHaveBeenCalledWith("/api/settings", { method: "POST", body: { setup_dismissed: false } });
  });

  it("stays, says why and offers another try when finishing fails", async () => {
    const onfinish = vi.fn();
    vi.mocked(api).mockRejectedValueOnce(new Error("Nope"));
    vi.mocked(toast).mockClear();
    await finishing({ fc: forecast(), onfinish });
    await userEvent.click(screen.getByRole("button", { name: "Finish setup" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Couldn’t finish setup: Nope");
    expect(onfinish).not.toHaveBeenCalled();
    expect(toast).not.toHaveBeenCalled();
    vi.mocked(api).mockResolvedValue({});
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(onfinish).toHaveBeenCalledOnce();
  });

  it("can be reopened with a step still to do, and Dismiss is still there early", async () => {
    app.state = { connected: true, setup: { ...done, budgets: false } };
    setupReview.open = true;
    render(SetupChecklist, { fc: forecast() });
    expect(screen.getByRole("heading", { name: "Review your forecast" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Finish setup" }));
    expect(setupReview.open).toBe(false);
  });

  it("leaves out the APR warning and ones put away on Overview", async () => {
    const apr = "Visa: the forecast carries part of its statements to the next one, but doesn’t count the interest on it: enter the card’s APR in Accounts › Connections.";
    const away = "Amex: choose which account pays it in Accounts › Connections.";
    await finishing({ fc: forecast({ dismissed_warnings: [away], warning_links: [
      { text: apr, href: "#accounts/connections" }, { text: away, href: "#accounts/connections" }] }) });
    expect(screen.getByText("No card payments need attention")).toBeInTheDocument();
  });

  it("Dismiss on a reopened review also closes the reopened flag, so the card can go", async () => {
    app.state = { connected: true, setup: { ...done, dismissed: true } };
    setupReview.open = true;
    vi.mocked(api).mockResolvedValue({});
    render(SetupChecklist, { fc: forecast() });
    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(setupReview.open).toBe(false);
  });

  it("Undo after finishing a reopened review puts back dismissed and the reopened review", async () => {
    app.state = { connected: true, setup: { ...done, dismissed: true } };
    setupReview.open = true;
    vi.mocked(api).mockImplementation(async (path: string, opts?: unknown) => {
      if (path === "/api/settings") app.state = { ...app.state!, setup: { ...app.state!.setup!, dismissed: !!(opts as { body?: { setup_dismissed?: boolean } } | undefined)?.body?.setup_dismissed } };
      return {} as never;
    });
    vi.mocked(toast).mockClear();
    render(SetupChecklist, { fc: forecast() });
    await userEvent.click(screen.getByRole("button", { name: "Finish setup" }));
    expect(setupReview.open).toBe(false);
    const [, opts] = vi.mocked(toast).mock.calls.at(-1) as unknown as [string, { action: { onClick: () => Promise<void> } }];
    await opts.action.onClick();
    const saves = vi.mocked(api).mock.calls.filter(([p]) => p === "/api/settings");
    expect(saves.at(-1)).toEqual(["/api/settings", { method: "POST", body: { setup_dismissed: true } }]);
    expect(setupReview.open).toBe(true);
  });

  it("counts a card with a statement but no paying account as needing attention", async () => {
    await finishing({ fc: forecast({ warning_links: [{ text: "Amex: choose which account pays it in Accounts › Connections.", href: "#accounts/connections" }] }) });
    expect(screen.getByText("1 card payment to look at")).toBeInTheDocument();
    expect(screen.getByText("Amex: choose which account pays it in Accounts › Connections.")).toBeInTheDocument();
    expect(screen.queryByText("No card payments need attention")).toBeNull();
  });

  it("keeps the early Dismiss and leaves the welcome screen without a review", async () => {
    await finishing({ fc: forecast() });
    expect(screen.getByRole("button", { name: "Dismiss" })).toBeInTheDocument();
    cleanup();
    app.state = { connected: false, setup: { ...done, bank: false } };
    render(SetupChecklist, { welcome: true });
    expect(screen.queryByRole("heading", { name: "Review your forecast" })).toBeNull();
  });
});

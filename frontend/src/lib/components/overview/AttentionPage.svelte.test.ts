// @vitest-environment jsdom
import { cleanup, render, screen, waitFor, within } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", async (orig) => ({ ...(await orig()), api: vi.fn(), newPage: vi.fn() }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));

import { api } from "$lib/api";
import { app } from "$lib/app.svelte";
import type { AppState, Overview as OverviewData } from "$lib/types";
import { toast } from "svelte-sonner";
import Dashboard from "../../../pages/Dashboard.svelte";
import { resetAttention } from "$lib/components/shell/shell.svelte";
import { forecastSheet, setupReview } from "./forecastSheet.svelte";

const TODAY = "2026-06-17";
const fc = (extra: Partial<OverviewData> = {}): OverviewData => ({
  today: TODAY, dates: [TODAY, "2026-06-18"], total: [1000, 900], low: { date: "2026-06-18", balance: 900 },
  accounts: [{ id: "chk", name: "Everyday Checking", kind: "checking", balance: 1000, balance_date: TODAY }],
  events: [], cards: [], unlinked_cards: [], warnings: [], warning_links: [], missed: [], budget: null, ...extra,
});
const VISA = "Rewards Visa: choose which account pays it in Accounts › Connections.";
const AMEX = "Enter Travel Amex’s latest statement so its payment is in the forecast.";
const warnings = (dismissed: string[] = []): Partial<OverviewData> => ({
  warnings: [VISA, AMEX],
  warning_links: [
    { text: VISA, href: "#accounts/connections", group: "cards", subject: "Rewards Visa", short: "No paying account · choose one", forecast: true },
    { text: AMEX, href: "#accounts/connections?account=amex", group: "cards", subject: "Travel Amex", short: "No statement · enter one", forecast: true },
  ],
  dismissed_warnings: dismissed,
});
const DONE = { bank: true, primary: true, recurring: true, budgets: true, dismissed: true };
const STATE: AppState = { connected: true, primary_account: "chk", horizon_days: 90, setup: DONE };

let reply: () => OverviewData | Promise<OverviewData>;
let saved: Record<string, unknown>[];
beforeEach(() => {
  saved = [];
  reply = () => fc();
  vi.mocked(api).mockReset();
  vi.mocked(api).mockImplementation(async (path: string, opts?: { method?: string; body?: unknown }) => {
    if (opts?.method) { saved.push(opts.body as Record<string, unknown>); return { ok: true } as never; }
    if (path.startsWith("/api/overview")) return (await reply()) as never;
    if (path === "/api/state") return app.state as never;
    return new Promise(() => {}) as never;
  });
  vi.mocked(toast).mockClear();
  vi.mocked(toast.error).mockClear();
  app.state = structuredClone(STATE);
  resetAttention();
  history.replaceState(null, "", "#dashboard/attention");
});
afterEach(() => { cleanup(); forecastSheet.open = false; setupReview.open = false; history.replaceState(null, "", "#dashboard"); });

const open = () => render(Dashboard, { sub: "attention" });
const lastUndo = () => (vi.mocked(toast).mock.calls.at(-1)![1] as unknown as { action: { onClick: () => Promise<void> } }).action.onClick();

describe("Needs attention (#dashboard/attention)", () => {
  it("lists what needs attention in sections, each row linking to where it's put right, with a count", async () => {
    reply = () => fc({ ...warnings(), missed: [{ key: "rec:7:2026-06-12", recurring_id: 7, name: "Gym", amount: -40, date: "2026-06-12" }] });
    app.state = { ...STATE, sync_warnings: ["Sample Bank: the login expired"] };
    open();
    expect(await screen.findByRole("heading", { level: 1, name: "Needs attention" })).toBeInTheDocument();
    expect(await screen.findByRole("img", { name: "4 things need attention" })).toHaveTextContent("4");
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual(["Connections", "Cards", "Recurring"]);
    expect(screen.getByRole("link", { name: /Sample Bank\s*the login expired/ })).toHaveAttribute("href", "#accounts/connections");
    expect(screen.getByRole("link", { name: /Rewards Visa\s*No paying account · choose one/ })).toHaveAttribute("href", "#accounts/connections");
    expect(screen.getByRole("link", { name: /Travel Amex/ })).toHaveAttribute("href", "#accounts/connections?account=amex");
    expect(screen.getByRole("link", { name: /Gym\s*5 days late · expected Jun\s12/ })).toHaveAttribute("href", "#recurring?item=7");
    expect(screen.getByRole("link", { name: "Close" })).toHaveAttribute("href", "#dashboard");
    expect(screen.queryByRole("heading", { name: "Dashboard" })).not.toBeInTheDocument();
  });

  it("asks for the forecast at the length last chosen, and nothing else the Overview loads", async () => {
    open();
    expect(await screen.findByText("Nothing needs attention.")).toBeInTheDocument();
    const paths = vi.mocked(api).mock.calls.map((c) => String(c[0]));
    expect(paths).toEqual(["/api/overview?days=90"]);
  });

  it("says when there's nothing to look at, with no count", async () => {
    open();
    expect(await screen.findByText("Nothing needs attention.")).toBeInTheDocument();
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Show / })).not.toBeInTheDocument();
  });

  it("shows three loading rows until the forecast arrives, and says why it couldn't, with Try again", async () => {
    let fail!: (e: Error) => void;
    reply = () => new Promise((_, no) => { fail = no; });
    open();
    expect(await screen.findByRole("list", { name: "Loading" })).toHaveAttribute("aria-busy", "true");
    expect(within(screen.getByRole("list", { name: "Loading" })).getAllByRole("listitem")).toHaveLength(3);
    fail(new Error("Runway didn’t answer"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn’t load what needs attention: Runway didn’t answer");
    reply = () => fc(warnings());
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("link", { name: /Rewards Visa/ })).toBeInTheDocument();
  });

  it("puts a row away with its message, brings it back with Undo, and lists it under Show N dismissed", async () => {
    reply = () => fc(warnings());
    open();
    await userEvent.click(await screen.findByRole("button", { name: "Dismiss Rewards Visa" }));
    await waitFor(() => expect(screen.queryByRole("link", { name: /Rewards Visa/ })).not.toBeInTheDocument());
    expect(saved.at(-1)).toEqual({ overview_warnings_dismissed: [VISA] });
    expect(screen.getByRole("img", { name: "1 thing needs attention" })).toBeInTheDocument();
    expect(toast).toHaveBeenLastCalledWith("Alert dismissed", expect.objectContaining({ action: expect.objectContaining({ label: "Undo" }) }));

    await lastUndo();
    expect(saved.at(-1)).toEqual({ overview_warnings_dismissed: [] });
    expect(await screen.findByRole("link", { name: /Rewards Visa/ })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Dismiss Rewards Visa" }));
    await userEvent.click(await screen.findByRole("button", { name: "Show 1 dismissed" }));
    const back = await screen.findByRole("button", { name: "Show again Rewards Visa" });
    expect(back.closest("li")).toHaveClass("opacity-80");
    expect(screen.getByRole("link", { name: /Rewards Visa/ })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Hide dismissed" }));
    await waitFor(() => expect(screen.queryByRole("link", { name: /Rewards Visa/ })).not.toBeInTheDocument());

    await userEvent.click(screen.getByRole("button", { name: "Show 1 dismissed" }));
    await userEvent.click(await screen.findByRole("button", { name: "Show again Rewards Visa" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Dismiss Rewards Visa" })).toBeInTheDocument());
    expect(saved.at(-1)).toEqual({ overview_warnings_dismissed: [] });
    expect(screen.queryByRole("button", { name: /dismissed$/ })).not.toBeInTheDocument();
  });

  it("keeps what's already put away, and the newest 50, when it puts another away", async () => {
    const old = Array.from({ length: 50 }, (_, i) => `An alert from before, number ${i}`);
    reply = () => fc(warnings(old));
    open();
    await userEvent.click(await screen.findByRole("button", { name: "Dismiss Rewards Visa" }));
    await waitFor(() => expect(saved).toHaveLength(1));
    expect(saved[0]).toEqual({ overview_warnings_dismissed: [...old.slice(1), VISA] });
  });

  it("Undo at the limit puts back the oldest one the dismissal pushed out", async () => {
    const old = Array.from({ length: 50 }, (_, i) => `An alert from before, number ${i}`);
    reply = () => fc(warnings(old));
    open();
    await userEvent.click(await screen.findByRole("button", { name: "Dismiss Rewards Visa" }));
    await waitFor(() => expect(saved).toHaveLength(1));
    await lastUndo();
    expect(saved.at(-1)).toEqual({ overview_warnings_dismissed: old });
  });

  it("keeps both when a second row is put away before the first has saved", async () => {
    reply = () => fc(warnings());
    open();
    const first = await screen.findByRole("button", { name: "Dismiss Rewards Visa" });
    const second = screen.getByRole("button", { name: "Dismiss Travel Amex" });
    let release!: () => void;
    const held = new Promise<void>((r) => { release = r; });
    const post = vi.mocked(api).getMockImplementation()!;
    let first_post = true;
    vi.mocked(api).mockImplementation(async (path, opts) => {
      if (opts?.method && first_post) { first_post = false; await held; }
      return post(path, opts);
    });
    await userEvent.click(first);
    await userEvent.click(second);
    release();
    await waitFor(() => expect(saved).toHaveLength(2));
    expect(saved[0]).toEqual({ overview_warnings_dismissed: [VISA] });
    expect(saved[1]).toEqual({ overview_warnings_dismissed: [VISA, AMEX] });
  });

  it("leaves a row up when putting it away couldn't be saved, and says why", async () => {
    reply = () => fc(warnings());
    vi.mocked(api).mockImplementation(async (path: string, opts?: { method?: string }) => {
      if (opts?.method) throw new Error("Network is down");
      if (path.startsWith("/api/overview")) return reply() as never;
      return new Promise(() => {}) as never;
    });
    open();
    await userEvent.click(await screen.findByRole("button", { name: "Dismiss Rewards Visa" }));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Network is down"));
    expect(screen.getByRole("link", { name: /Rewards Visa/ })).toBeInTheDocument();
    expect(toast).not.toHaveBeenCalledWith("Alert dismissed", expect.anything());
  });

  it("shows the first 7 rows and reveals the rest in place with Show N more", async () => {
    const links = Array.from({ length: 9 }, (_, i) => ({ text: `Card ${i}: choose which account pays it in Accounts › Connections.`, href: "#accounts/connections",
      group: "cards" as const, subject: `Card ${i}`, short: "No paying account · choose one" }));
    reply = () => fc({ warning_links: links });
    open();
    await userEvent.click(await screen.findByRole("button", { name: "Show 2 more" }));
    expect(screen.getByRole("link", { name: /Card 8/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /more$/ })).not.toBeInTheDocument();
  });

  it("can't put away the missing forecast account, which opens the forecast settings", async () => {
    reply = () => fc({ accounts: [] });
    open();
    expect(await screen.findByRole("link", { name: /No account to forecast yet/ })).toHaveAttribute("href", "#dashboard?forecast");
    expect(screen.queryByRole("button", { name: /^Dismiss / })).not.toBeInTheDocument();
  });
});

describe("Needs attention: setup", () => {
  it("opens the checklist below its own list, which says how far along it is", async () => {
    app.state = { ...STATE, setup: { ...DONE, budgets: false, dismissed: false } };
    open();
    const row = await screen.findByRole("button", { name: /Finish setting up\s*3 of 4 done/ });
    expect(screen.getByRole("img", { name: "1 thing needs attention" })).toBeInTheDocument();
    expect(row).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(row);
    expect(row).toHaveAttribute("aria-expanded", "true");
    expect(document.getElementById("setup-checklist")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Budget" })).toHaveAttribute("href", "#budget");
  });

  it("opens straight to the review once all four steps are done, and Finish setup goes to the Overview", async () => {
    app.state = { ...STATE, setup: { ...DONE, dismissed: false } };
    open();
    await userEvent.click(await screen.findByRole("button", { name: /Setup is done\s*Review your forecast/ }));
    expect(await screen.findByRole("heading", { name: "Review your forecast" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Finish setup" }));
    await waitFor(() => expect(location.hash).toBe("#dashboard"));
    expect(saved).toContainEqual({ setup_dismissed: true });
  });

  it("chooses the forecast account in the forecast settings, on the Overview", async () => {
    app.state = { ...STATE, primary_account: null, setup: { ...DONE, primary: false, dismissed: false } };
    open();
    await userEvent.click(await screen.findByRole("button", { name: /^Finish setting up/ }));
    await userEvent.click(screen.getByRole("button", { name: "Choose" }));
    expect(forecastSheet.open).toBe(true);
    expect(location.hash).toBe("#dashboard");
  });

  it("is put away as the checklist is, with its Undo", async () => {
    app.state = { ...STATE, setup: { ...DONE, recurring: false, dismissed: false } };
    open();
    await userEvent.click(await screen.findByRole("button", { name: "Dismiss Finish setting up" }));
    expect(saved).toEqual([{ setup_dismissed: true }]);
    app.state = { ...app.state!, setup: { ...app.state!.setup!, dismissed: true } };
    await waitFor(() => expect(screen.queryByRole("button", { name: /^Finish setting up/ })).not.toBeInTheDocument());
    expect(toast).toHaveBeenLastCalledWith("Setup checklist dismissed", expect.anything());
    app.state = { ...app.state!, setup: { ...app.state!.setup!, dismissed: false } };
    await lastUndo();
    expect(saved.at(-1)).toEqual({ setup_dismissed: false });
    expect(await screen.findByRole("button", { name: /^Finish setting up/ })).toBeInTheDocument();
  });

  it("stays while a review brought back from the forecast settings is open", async () => {
    setupReview.open = true;
    open();
    expect(await screen.findByRole("button", { name: /Setup is done\s*Review your forecast/ })).toBeInTheDocument();
  });
});

// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor, within } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("$lib/api")>()), api: vi.fn(), newPage: vi.fn() }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));

import { api } from "$lib/api";
import { app } from "$lib/app.svelte";
import { fmt0, isoDay } from "$lib/format";
import { comingUp } from "$lib/components/overview/comingUp";
import { outCents } from "$lib/components/recurring/calendar";
import { UNDO_MS } from "$lib/undo";
import type { DismissedSuggestion, RecurringItem, Suggestion } from "$lib/components/recurring/types";
import type { Account, ForecastEvent, Overview } from "$lib/types";
import { toast } from "svelte-sonner";
import Recurring from "./RecurringView.svelte";

const accounts: Account[] = [{ id: "a1", name: "Checking", kind: "checking" }, { id: "a2", name: "Old", kind: "checking", hidden: true }];
const item = (extra: Partial<RecurringItem> = {}): RecurringItem => ({
  id: 1, name: "Rent", account_id: "a1", amount: -1500, frequency: "monthly", anchor_date: "2026-03-01", active: 1, matched_count: 0, next_date: "2026-04-01", ...extra,
});
const suggestion = (extra: Partial<Suggestion> = {}): Suggestion => ({ key: "a1|netflix|monthly", account_id: "a1", name: "Netflix", match: "NETFLIX", amount: -15.49, frequency: "monthly", anchor_date: "2026-03-05", count: 6, ...extra });
const gone = (extra: Partial<DismissedSuggestion> = {}): DismissedSuggestion => ({ key: "a1|hulu|monthly", account_id: "a1", account_name: "Checking", match: "hulu", frequency: "monthly", ...extra });
// The forecast Next 30 days and the calendar read (GET /api/overview): nothing coming, unless a test says otherwise.
const emptyForecast = () => ({ today: isoDay(), dates: [], total: [], low: null, accounts: [{ id: "a1", name: "Checking", kind: "checking", balance: 100 }], events: [], fees: [], charges: [], cards: [], warnings: [] });
const serve = (items: RecurringItem[], suggestions: Suggestion[] = [], more: Record<string, unknown> = {}) =>
  vi.mocked(api).mockImplementation(async (path: string, opts?: { method?: string }) => {
    if (path in more) return more[path] as never;
    if (path.startsWith("/api/overview")) return emptyForecast() as never;
    if (path === "/api/accounts") return accounts as never;
    if (path === "/api/recurring" && !opts?.method) return items as never;
    if (path === "/api/recurring/suggestions") return suggestions as never;
    if (path === "/api/recurring/suggestions/dismissed") return [] as never;
    return { linked: 0 } as never;
  });

beforeEach(() => { vi.mocked(api).mockReset(); app.state = { connected: true }; vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date(2026, 2, 20, 12)); });
// An item's sheet left open locks the page behind it (pointer-events) until it closes, so close it before the next test.
afterEach(async () => {
  vi.useRealTimers(); location.hash = "";
  if (screen.queryByRole("dialog")) { await userEvent.keyboard("{Escape}"); await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument()); }
});

// Escape closes the open item's sheet; the page behind it takes clicks again once it has gone.
const closeSheet = async () => {
  await userEvent.keyboard("{Escape}");
  await waitFor(() => { expect(screen.queryByRole("dialog")).not.toBeInTheDocument(); expect(document.body.style.pointerEvents).not.toBe("none"); });
};

const AMOUNT = { selector: 'input[name="amount"]' };

describe("Recurring page", () => {
  it("opens the sheet of the item a link names (#recurring?item=2) and brings its row into view", async () => {
    const seen = vi.fn();
    Element.prototype.scrollIntoView = seen;
    location.hash = "#recurring?item=2";
    serve([item(), item({ id: 2, name: "Paycheck", amount: 3000 })]);
    render(Recurring);
    expect(await screen.findByRole("dialog", { name: "Paycheck" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog", { name: "Rent" })).not.toBeInTheDocument();
    expect(seen).toHaveBeenCalledTimes(1);
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("splits items into money in and money out", async () => {
    serve([item(), item({ id: 2, name: "Paycheck", amount: 3000 })]);
    render(Recurring);
    const inn = await screen.findByRole("region", { name: "Money in" });
    const out = screen.getByRole("region", { name: "Money out" });
    expect(within(inn).getByText("Paycheck")).toBeInTheDocument();
    expect(within(inn).getByText("+$3,000.00")).toHaveClass("text-good");
    expect(within(out).getByText("Rent")).toBeInTheDocument();
    expect(within(out).getByText("−$1,500.00")).toBeInTheDocument();
  });

  it("classifies an item by the amount the forecast expects rather than its fixed amount", async () => {
    serve([item({ id: 3, name: "Refund-ish", amount: 0, expected_amount: 40, amount_mode: "avg3" })]);
    render(Recurring);
    expect(within(await screen.findByRole("region", { name: "Money in" })).getByText("Refund-ish")).toBeInTheDocument();
  });

  it("summarizes an item: how often, when it's next due and how many matched", async () => {
    serve([item({ matched_count: 4 })]);
    render(Recurring);
    expect(await screen.findByText("monthly · in 12 days · 4 matched")).toBeInTheDocument();
  });

  it("says when one is late, in the warning color, and lists each group late first, then soonest due", async () => {
    serve([item({ id: 1, name: "Water", next_date: "2026-05-02" }), item({ id: 2, name: "Phone", next_date: "2026-03-21" }),
      item({ id: 3, name: "Rent", late_date: "2026-03-17", next_date: "2026-04-17" }), item({ id: 4, name: "Gym", active: 0, next_date: "2026-03-20" })]);
    render(Recurring);
    const out = await screen.findByRole("region", { name: "Money out" });
    expect([...out.querySelectorAll("[data-recurring]")].map((d) => d.getAttribute("data-recurring"))).toEqual(["3", "2", "1", "4"]);
    expect(within(out).getByText("3 days late")).toHaveClass("text-warning");
    expect(within(out).getByText("monthly · tomorrow")).not.toHaveClass("text-warning");
    expect(within(out).getByText(/^monthly · next May.2$/)).toBeInTheDocument();
  });

  it("says what each group comes to a month, at the amounts the forecast expects", async () => {
    serve([item({ amount: -1200 }), item({ id: 2, name: "Gym", amount: -30, expected_amount: -30, frequency: "weekly" }),
      item({ id: 3, name: "Pay", amount: 1500, frequency: "biweekly" }), item({ id: 4, name: "Old", amount: -500, active: 0 })]);
    render(Recurring);
    expect(within(await screen.findByRole("region", { name: "Money out" })).getByText("≈ $1,330 a month out")).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Money in" })).getByText("≈ $3,250 a month in")).toBeInTheDocument();
  });

  it("badges a fixed amount the last payments all missed with what they came to", async () => {
    serve([item({ amount: -80, suggested_amount: -87.4 }), item({ id: 2, name: "Electric", amount_mode: "avg3", suggested_amount: -90 })]);
    render(Recurring);
    expect(await screen.findByText("Usually $87.40")).toBeInTheDocument();
    expect(screen.getAllByText(/^Usually/)).toHaveLength(1);
  });

  it("summarizes a one-time item by its date, before and after it comes", async () => {
    serve([item({ id: 1, name: "Tax refund", amount: 1240, frequency: "once", anchor_date: "2026-04-20", next_date: "2026-04-20" }),
      item({ id: 2, name: "Deposit back", amount: 500, frequency: "once", anchor_date: "2026-02-10", next_date: null, matched_count: 1 })]);
    render(Recurring);
    expect(await screen.findByText("one-time · Apr 20")).toBeInTheDocument();
    expect(screen.getByText("one-time · Feb 10 · 1 matched")).toBeInTheDocument();
  });

  it("marks a paused item, and one that missed a payment", async () => {
    serve([item({ active: 0 }), item({ id: 2, name: "Water", missed: [{ key: "rec:2:2026-03-01", name: "Water", amount: -40, date: "2026-03-01", recurring_id: 2 }] })]);
    render(Recurring);
    expect(await screen.findByText("Paused")).toBeInTheDocument();
    expect(screen.getByText("missed a payment")).toHaveClass("text-warning");
  });

  describe("overdue (missed payments)", () => {
    const missed = { key: "rec:2:2026-03-02", name: "Water", amount: -40, date: "2026-03-02", recurring_id: 2 };

    it("lists missed payments at the top, how late each is, with Link a transaction and Skip this one", async () => {
      serve([item(), item({ id: 2, name: "Water", account_name: "Checking", missed: [missed] })]);
      render(Recurring);
      const group = await screen.findByRole("heading", { name: "Overdue" });
      const list = group.closest("section")!;
      expect(within(list).getByText("Water")).toBeInTheDocument();
      expect(within(list).getByText("18 days late")).toBeInTheDocument();
      expect(within(list).getByText(/due Mar.2 · Checking/)).toBeInTheDocument();
      expect(group.compareDocumentPosition(screen.getByRole("region", { name: "Money out" })) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      expect(within(list).getByRole("button", { name: "Link a transaction" })).toBeInTheDocument();
    });

    it("skipping one takes it off the list and off its item's line; Undo puts both back", async () => {
      serve([item({ id: 2, name: "Water", missed: [missed] })], [], { "/api/overrides": { ok: true } });
      render(Recurring);
      await userEvent.click(await screen.findByRole("button", { name: "Skip this one" }));
      await waitFor(() => expect(screen.queryByRole("heading", { name: "Overdue" })).not.toBeInTheDocument());
      expect(screen.queryByText("missed a payment")).not.toBeInTheDocument();
      expect(api).toHaveBeenCalledWith("/api/overrides", { method: "POST", body: { key: missed.key, amount: 0 } });
      const [, opts] = vi.mocked(toast).mock.calls.at(-1)! as unknown as [string, { action: { onClick: () => Promise<void> } }];
      await opts.action.onClick();
      expect(await screen.findByRole("heading", { name: "Overdue" })).toBeInTheDocument();
      expect(screen.getByText("missed a payment")).toBeInTheDocument();
    });

    describe("several missed by one item", () => {
      const gym = (date: string) => ({ key: `rec:3:${date}`, name: "Gym", amount: -25, date, recurring_id: 3 });
      const three = [gym("2026-03-16"), gym("2026-03-02"), gym("2026-03-09")];
      const run = ["rec:3:2026-03-02", "rec:3:2026-03-09", "rec:3:2026-03-16"];

      it("groups them into one row with how many since when, Skip all and Show each listing them", async () => {
        serve([item({ id: 3, name: "Gym", amount: -25, account_name: "Checking", missed: three })]);
        render(Recurring);
        const list = (await screen.findByRole("heading", { name: "Overdue" })).closest("section")!;
        expect(within(list).getAllByText("Gym")).toHaveLength(1);
        expect(within(list).getByText("3 missed")).toHaveClass("text-warning");
        expect(within(list).getByText(/since Mar.2 · Checking/)).toBeInTheDocument();
        expect(within(list).getByRole("button", { name: "Skip all 3" })).toBeInTheDocument();
        expect(within(list).queryByRole("button", { name: "Skip this one" })).not.toBeInTheDocument();
        expect(within(list).queryByRole("button", { name: "Mark as ended" })).not.toBeInTheDocument();
        await userEvent.click(within(list).getByRole("button", { name: "Show each" }));
        const each = within(list).getByRole("list", { name: "Each missed payment of Gym" });
        expect(within(each).getAllByRole("listitem")).toHaveLength(3);
        expect(within(each).getAllByRole("button", { name: "Skip this one" })).toHaveLength(3);
        expect([...each.querySelectorAll("[data-missed]")].map((e) => e.getAttribute("data-missed"))).toEqual(["rec:3:2026-03-16", "rec:3:2026-03-09", "rec:3:2026-03-02"]);
      });

      it("puts the item that missed the most first, then the one missed longest ago", async () => {
        serve([item({ id: 2, name: "Water", missed: [missed] }), item({ id: 4, name: "Phone", missed: [{ ...missed, key: "rec:4:2026-03-01", name: "Phone", date: "2026-03-01", recurring_id: 4 }] }),
          item({ id: 3, name: "Gym", amount: -25, missed: three })]);
        render(Recurring);
        const list = (await screen.findByRole("heading", { name: "Overdue" })).closest("section")!;
        const names = within(list).getAllByText(/^(Gym|Water|Phone)$/).map((e) => e.textContent);
        expect(names).toEqual(["Gym", "Phone", "Water"]);
      });

      it("skips them all in one request, and one Undo puts back what they had", async () => {
        const previous = run.map((key) => ({ key, amount: null }));
        serve([item({ id: 3, name: "Gym", amount: -25, missed: three })], [], { "/api/recurring/3/skip-missed": { ok: true, keys: run, previous } });
        render(Recurring);
        await userEvent.click(await screen.findByRole("button", { name: "Skip all 3" }));
        expect(api).toHaveBeenCalledWith("/api/recurring/3/skip-missed", { method: "POST", body: {} });
        await waitFor(() => expect(screen.queryByRole("heading", { name: "Overdue" })).not.toBeInTheDocument());
        expect(screen.queryByText("missed 3")).not.toBeInTheDocument();
        const [message, opts] = vi.mocked(toast).mock.calls.at(-1)! as unknown as [string, { action: { onClick: () => Promise<void> } }];
        expect(message).toBe("Skipped 3 missed payments of Gym");
        await opts.action.onClick();
        expect(api).toHaveBeenCalledWith("/api/recurring/3/skip-missed", { method: "POST", body: { restore: previous } });
        expect(await screen.findByText("3 missed")).toBeInTheDocument();
      });

      it("offers Mark as ended after three in a row, ends it and loads the page again; Undo puts its end date back", async () => {
        let ended = false;
        vi.mocked(api).mockImplementation(async (path: string, opts?: { method?: string; body?: unknown }) => {
          if (path === "/api/accounts") return accounts as never;
          if (path === "/api/recurring" && !opts?.method) return [item({ id: 3, name: "Gym", amount: -25, ...(ended ? { end_date: "2026-03-01" } : { missed: three, missed_run: run }) })] as never;
          if (path === "/api/recurring/3/end") {
            ended = !(opts?.body as { restore?: unknown }).restore;
            return (ended ? { ok: true, end_date: "2026-03-01", previous: { end_date: null } } : { ok: true }) as never;
          }
          return [] as never;
        });
        render(Recurring);
        await userEvent.click(await screen.findByRole("button", { name: "Mark as ended" }));
        expect(api).toHaveBeenCalledWith("/api/recurring/3/end", { method: "POST", body: {} });
        await waitFor(() => expect(screen.queryByRole("heading", { name: "Overdue" })).not.toBeInTheDocument());
        const [message, opts] = vi.mocked(toast).mock.calls.at(-1)! as unknown as [string, { action: { onClick: () => Promise<void> } }];
        expect(message).toBe("Marked Gym as ended");
        await opts.action.onClick();
        expect(api).toHaveBeenCalledWith("/api/recurring/3/end", { method: "POST", body: { restore: { end_date: null } } });
        expect(await screen.findByText("3 missed")).toBeInTheDocument();
      });

      it("links the latest of them from Link…", async () => {
        serve([item({ id: 3, name: "Gym", amount: -25, missed: three })], [], { "/api/recurring/3/candidates?date=2026-03-16": [] });
        render(Recurring);
        await userEvent.click(await screen.findByRole("button", { name: /^Link a transaction to Gym on Mar.16$/ }));
        expect(api).toHaveBeenCalledWith("/api/recurring/3/candidates?date=2026-03-16");
      });
    });

    it("links a payment from the list it offers", async () => {
      serve([item({ id: 2, name: "Water", missed: [missed] })], [], {
        "/api/recurring/2/candidates?date=2026-03-02": [{ id: "t9", posted: "2026-03-04", amount: -41.2, name: "City Water" }],
        "/api/transactions/t9/recurring": { ok: true } });
      render(Recurring);
      await userEvent.click(await screen.findByRole("button", { name: "Link a transaction" }));
      await userEvent.click(await screen.findByRole("button", { name: /^Link City Water on Mar.4$/ }));
      expect(api).toHaveBeenCalledWith("/api/transactions/t9/recurring", { method: "POST", body: { recurring_id: 2 } });
      await waitFor(() => expect(screen.queryByRole("heading", { name: "Overdue" })).not.toBeInTheDocument());
    });

    it("offers Also match in a toast that stays as long as an Undo toast, not the 6s default", async () => {
      serve([item({ id: 2, name: "Water", missed: [missed] })], [], {
        "/api/recurring/2/candidates?date=2026-03-02": [{ id: "t9", posted: "2026-03-04", amount: -41.2, name: "City Water" }],
        "/api/transactions/t9/recurring": { ok: true, suggest_text: "city water" } });
      render(Recurring);
      await userEvent.click(await screen.findByRole("button", { name: "Link a transaction" }));
      await userEvent.click(await screen.findByRole("button", { name: /^Link City Water on Mar.4$/ }));
      await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Linked to Water", expect.objectContaining({
        description: "Also match “city water” from now on?", duration: UNDO_MS, action: expect.objectContaining({ label: "Also match" }) })));
      expect(UNDO_MS).toBe(10_000);
    });
  });

  it("opens the add form by itself when there's nothing yet, with the primary account chosen", async () => {
    app.state = { connected: true, primary_account: "a1" };
    serve([]);
    render(Recurring);
    expect(await screen.findByRole("heading", { name: "Add a recurring item" })).toBeInTheDocument();
    expect(screen.queryByText(/No recurring items yet/)).not.toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: /Account/ })).toHaveValue("a1");
    expect(screen.queryByRole("button", { name: "Cancel" })).not.toBeInTheDocument();
  });

  it("offers hidden accounts nowhere but on the item that uses them", async () => {
    app.state = { connected: true };
    serve([]);
    render(Recurring);
    await screen.findByRole("heading", { name: "Add a recurring item" });
    expect(screen.queryByRole("option", { name: "Old" })).not.toBeInTheDocument();
  });

  it("keeps the add form closed when there are items, until you press Add", async () => {
    serve([item()]);
    render(Recurring);
    await screen.findByText("Rent");
    expect(screen.queryByRole("heading", { name: "Add a recurring item" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Add" }));
    expect(await screen.findByRole("heading", { name: "Add a recurring item" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("heading", { name: "Add a recurring item" })).not.toBeInTheDocument();
  });

  describe("the logo", () => {
    it("shows the item's logo, and falls back to its category's icon without one", async () => {
      serve([item({ logo: "/api/merchants/m-rent/logo" }), item({ id: 2, name: "Water", logo: null })]);
      const { container } = render(Recurring);
      await screen.findByText("Rent");
      expect(container.querySelectorAll("img[src='/api/merchants/m-rent/logo']")).toHaveLength(1);
      expect(screen.getByRole("button", { name: "Logo for Water" })).toBeInTheDocument();
    });

    it("lets you choose it by the item's name with the same picker as Transactions, then refreshes the list", async () => {
      let list = [item()];
      serve(list, [], { "/api/merchants/logo-options?name=Rent": { choice: null, searchable: true, configured: true, candidates: [{ name: "Landlord", domain: "landlord.com" }], error: null } });
      const base = vi.mocked(api).getMockImplementation()!;
      vi.mocked(api).mockImplementation(async (path: string, opts?: { method?: string }) => {
        if (path === "/api/recurring" && !opts?.method) return list as never;
        if (path === "/api/merchants/logo") { list = [item({ logo: "/api/merchants/site%3Alandlord.com/logo" })]; return { ok: true } as never; }
        return base(path, opts as never);
      });
      const { container } = render(Recurring);
      await userEvent.click(await screen.findByRole("button", { name: "Logo for Rent" }));
      expect(screen.queryByText("Landlord")).toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: /Landlord/ }));
      expect(api).toHaveBeenCalledWith("/api/merchants/logo", { method: "POST", body: { name: "Rent", website: "landlord.com" } });
      await waitFor(() => expect(container.querySelector("img[src='/api/merchants/site%3Alandlord.com/logo']")).toBeInTheDocument());
    });

    it("wears its account's bank as a small badge on the logo, and none without one or when the bank's mark is the icon", async () => {
      app.state = { connected: true, brands: { a1: { institution: "Chase", src: "/api/merchants/brand%3Achase/logo" } } };
      serve([item({ logo: "/api/merchants/m-rent/logo", account_name: "Checking" }), item({ id: 2, name: "Water", account_id: "gone", logo: "/api/merchants/m-w/logo" }),
        item({ id: 3, name: "Gym", logo: null })]);
      render(Recurring);
      await screen.findByText("Rent");
      const badges = document.querySelectorAll("[data-account-badge]");
      expect(badges).toHaveLength(1);
      expect(badges[0].closest("[data-recurring]")).toHaveAttribute("data-recurring", "1");
      expect(badges[0]).toHaveAttribute("title", "Checking");
      expect(badges[0].querySelector("img")).toHaveAttribute("src", "/api/merchants/brand%3Achase/logo");
    });

    it("doesn't open the item when you click its logo", async () => {
      serve([item()], [], { "/api/merchants/logo-options?name=Rent": { choice: null, searchable: false, configured: false, candidates: [], error: null } });
      render(Recurring);
      await userEvent.click(await screen.findByRole("button", { name: "Logo for Rent" }));
      const panel = await screen.findByRole("dialog", { name: "Logo for Rent" });
      expect(screen.queryByRole("dialog", { name: "Rent" })).not.toBeInTheDocument();
      await userEvent.click(within(panel).getByText("Logo for Rent"));
      expect(screen.queryByRole("dialog", { name: "Rent" })).not.toBeInTheDocument();
      expect(screen.getByRole("dialog", { name: "Logo for Rent" })).toBeInTheDocument();
    });
  });

  describe("the add form", () => {
    const open = async (more: Record<string, unknown> = {}) => {
      app.state = { connected: true, primary_account: "a1" };
      vi.mocked(api).mockImplementation(async (path: string, opts?: { method?: string }) => {
        if (path in more) return more[path] as never;
        if (path === "/api/accounts") return accounts as never;
        if (path === "/api/recurring" && opts?.method === "POST") return { linked: 3 } as never;
        return [] as never;
      });
      render(Recurring);
      await screen.findByRole("heading", { name: "Add a recurring item" });
    };
    const posted = () => vi.mocked(api).mock.calls.filter((c) => c[0] === "/api/recurring" && (c[1] as { method?: string } | undefined)?.method === "POST");
    const addButton = () => screen.getAllByRole("button", { name: /^(Add|Adding…)$/ }).at(-1)!;

    it("adds an item and says how many past transactions it matched; money out is the default, stored negative", async () => {
      await open();
      await userEvent.type(screen.getByRole("textbox", { name: /Name/ }), "Gym");
      await userEvent.type(screen.getByLabelText(/Amount/, AMOUNT), "120");
      await userEvent.click(addButton());
      await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Added · matched 3 past transactions"));
      expect(posted()[0][1]).toMatchObject({ method: "POST", body: { name: "Gym", account_id: "a1", amount: -120, frequency: "monthly", anchor_date: isoDay(), active: 1 } });
    });

    it("adds a one-time item on its date", async () => {
      await open();
      await userEvent.type(screen.getByRole("textbox", { name: /Name/ }), "Tax refund");
      await userEvent.click(screen.getByRole("radio", { name: "Money in" }));
      await userEvent.type(screen.getByLabelText(/Amount/, AMOUNT), "1240");
      await userEvent.selectOptions(screen.getByRole("combobox", { name: /How often/ }), "once");
      const day = screen.getByLabelText(/^Date/);
      await userEvent.clear(day);
      await userEvent.type(day, "2026-04-20");
      await userEvent.click(addButton());
      await waitFor(() => expect(posted()).toHaveLength(1));
      expect(posted()[0][1]).toMatchObject({ body: { name: "Tax refund", amount: 1240, frequency: "once", anchor_date: "2026-04-20" } });
    });

    it("stores money in as a positive amount, and ignores a minus you type", async () => {
      await open();
      await userEvent.type(screen.getByRole("textbox", { name: /Name/ }), "Paycheck");
      await userEvent.click(screen.getByRole("radio", { name: "Money in" }));
      await userEvent.type(screen.getByLabelText(/Amount/, AMOUNT), "3100.50");
      await userEvent.click(addButton());
      await waitFor(() => expect(posted()).toHaveLength(1));
      expect((posted()[0][1] as { body: { amount: number } }).body.amount).toBe(3100.5);
    });

    it("uses the direction you pick even if you pick it after typing the amount", async () => {
      await open();
      await userEvent.type(screen.getByRole("textbox", { name: /Name/ }), "Paycheck");
      await userEvent.type(screen.getByLabelText(/Amount/, AMOUNT), "-40");
      await userEvent.click(screen.getByRole("radio", { name: "Money in" }));
      await userEvent.click(addButton());
      await waitFor(() => expect(posted()).toHaveLength(1));
      expect((posted()[0][1] as { body: { amount: number } }).body.amount).toBe(40);
    });

    it("starts on money out and today's date, with the amount asking for a plain positive number", async () => {
      await open();
      expect(screen.getByRole("radio", { name: "Money out" })).toBeChecked();
      expect(screen.getByLabelText(/A scheduled date/)).toHaveValue(isoDay());
      expect(screen.getByLabelText(/Amount/, AMOUNT)).toHaveAttribute("placeholder", "120.00");
      expect(screen.getByRole("textbox", { name: /Name/ })).toHaveAttribute("aria-required", "true");
    });

    it("keeps amount to forecast, merchant text and the end date under More options, says what's in it, and puts the help in tooltips", async () => {
      await open();
      expect(screen.getByText("More options")).toBeInTheDocument();
      expect(screen.getByText("always the amount above · matches the name")).toBeInTheDocument();
      expect(screen.getByRole("textbox", { name: /Merchant text/ })).toHaveAttribute("placeholder", "Text in the bank’s description");
      expect(screen.getByRole("textbox", { name: /Merchant text/ })).not.toHaveAttribute("title");
      expect(screen.getByLabelText("Ends on")).toHaveValue("");
      expect(screen.getByRole("combobox", { name: /Amount to forecast/ })).toHaveAttribute("title", expect.stringMatching(/^Use the recent payments/));
    });

    it("shows the account in the main fields, not under More options", async () => {
      await open();
      const account = screen.getByRole("combobox", { name: /Account/ });
      expect(account).toHaveValue("a1");
      expect(account.closest("details")).toBeNull();
    });

    it("words the name placeholder for the direction picked", async () => {
      await open();
      const name = screen.getByRole("textbox", { name: /Name/ });
      expect(name).toHaveAttribute("placeholder", "e.g. Rent");
      await userEvent.click(screen.getByRole("radio", { name: "Money in" }));
      expect(name).toHaveAttribute("placeholder", "e.g. Paycheck");
      await userEvent.click(screen.getByRole("radio", { name: "Money out" }));
      expect(name).toHaveAttribute("placeholder", "e.g. Rent");
    });

    it("explains the scheduled date in view, and calls a one-time item's just Date", async () => {
      await open();
      expect(screen.getByLabelText(/A scheduled date/)).toHaveAccessibleDescription(/Choose a date this payment occurs\. Future dates follow this schedule\./);
      expect(screen.getByText("Choose a date this payment occurs. Future dates follow this schedule.")).toBeVisible();
      await userEvent.selectOptions(screen.getByRole("combobox", { name: /How often/ }), "once");
      expect(screen.getByLabelText(/^Date/)).toBeInTheDocument();
      expect(screen.queryByText(/Choose a date this payment occurs/)).not.toBeInTheDocument();
    });

    describe("next dates preview", () => {
      const previews = () => vi.mocked(api).mock.calls.filter((c) => c[0] === "/api/recurring/preview");
      const fill = async (amount = "50") => {
        await userEvent.type(screen.getByLabelText(/Amount/, AMOUNT), amount);
        await userEvent.clear(screen.getByLabelText(/A scheduled date/));
        await userEvent.type(screen.getByLabelText(/A scheduled date/), "2026-03-31");
      };

      it("says what's missing instead of showing dates while the draft is incomplete, and asks for nothing", async () => {
        await open({ "/api/recurring/preview": { dates: ["2026-04-01"] } });
        expect(screen.getByText(/Dates show once the schedule is complete\. Enter an amount, like 120\.00\./)).toBeInTheDocument();
        await userEvent.selectOptions(screen.getByRole("combobox", { name: /How often/ }), "semimonthly");
        await userEvent.type(screen.getByLabelText(/Amount/, AMOUNT), "50");
        expect(screen.getByText(/List the days of the month, like 1, 15\./)).toBeInTheDocument();
        await new Promise((r) => setTimeout(r, 400));
        expect(previews()).toHaveLength(0);
        expect(screen.queryByText("Tue, Mar 31")).not.toBeInTheDocument();
      });

      it("shows the three next dates the server works out, with the signed amount, direction and account", async () => {
        await open({ "/api/recurring/preview": { dates: ["2026-03-31", "2026-04-30", "2026-05-29"] } });
        await fill();
        const box = await screen.findByText("Tue, Mar 31");
        const items = within(box.closest<HTMLElement>("section")!).getAllByRole("listitem");
        expect(items).toHaveLength(3);
        expect(items[0]).toHaveTextContent("Tue, Mar 31 −$50.00 Money out · Checking");
        expect(items[2]).toHaveTextContent("Fri, May 29");
        expect(previews().at(-1)![1]).toMatchObject({ method: "POST", body: { frequency: "monthly", anchor_date: "2026-03-31", amount: -50 } });
      });

      it("keeps the entered amount when the direction changes, and asks again with the other sign", async () => {
        await open({ "/api/recurring/preview": { dates: ["2026-03-31"] } });
        await fill();
        await screen.findByText("Tue, Mar 31");
        await userEvent.click(screen.getByRole("radio", { name: "Money in" }));
        const li = (await screen.findByText("Money in · Checking")).closest("li")!;
        expect(li).toHaveTextContent("+$50.00");
        expect(screen.getByLabelText(/Amount/, AMOUNT)).toHaveValue("50");
        await waitFor(() => expect(previews().at(-1)![1]).toMatchObject({ body: { amount: 50 } }));
      });

      it("lists two occurrences that settle on the same day (a semimonthly schedule can) without a duplicate-key error", async () => {
        const err = vi.spyOn(console, "error").mockImplementation(() => {});
        await open({ "/api/recurring/preview": { dates: ["2026-03-31", "2026-03-31", "2026-04-15"] } });
        await fill();
        await userEvent.selectOptions(screen.getByRole("combobox", { name: /How often/ }), "semimonthly");
        await userEvent.type(screen.getByLabelText(/Days of the month/), "30, 31");
        const rows = await screen.findAllByText("Tue, Mar 31");
        expect(rows).toHaveLength(2);
        expect(err).not.toHaveBeenCalled();
        err.mockRestore();
      });

      it("shows a single date for a one-time item", async () => {
        await open({ "/api/recurring/preview": { dates: ["2026-04-20"] } });
        await userEvent.type(screen.getByLabelText(/Amount/, AMOUNT), "50");
        await userEvent.selectOptions(screen.getByRole("combobox", { name: /How often/ }), "once");
        await screen.findByText("Mon, Apr 20");
        expect(screen.getByRole("heading", { name: "When it comes" })).toBeInTheDocument();
        expect(screen.getAllByRole("listitem").filter((l) => l.closest("[data-preview]"))).toHaveLength(1);
      });

      it("says so when the dates can't be worked out, and keeps what was entered", async () => {
        await open();
        const served = vi.mocked(api).getMockImplementation()!;
        vi.mocked(api).mockImplementation(async (path, opts) => {
          if (path === "/api/recurring/preview") throw new Error("The schedule is wrong");
          return served(path, opts);
        });
        await fill();
        expect(await screen.findByText("The schedule is wrong")).toBeInTheDocument();
        expect(screen.getByLabelText(/Amount/, AMOUNT)).toHaveValue("50");
      });
    });

    it("drops the required-fields sentence: the stars mark them", async () => {
      await open();
      expect(screen.queryByText(/Fields marked \* are required/)).not.toBeInTheDocument();
    });

    it("says what's missing next to each field instead of only in a toast, and doesn't send anything", async () => {
      await open();
      await userEvent.click(addButton());
      const name = screen.getByRole("textbox", { name: /Name/ });
      const amount = screen.getByLabelText(/Amount/, AMOUNT);
      expect(name).toHaveAttribute("aria-invalid", "true");
      expect(name).toHaveAccessibleDescription("Enter a name, like Paycheck or Rent.");
      expect(amount).toHaveAttribute("aria-invalid", "true");
      expect(amount).toHaveAccessibleDescription("Enter an amount, like 120.00.");
      expect(name).toHaveFocus();
      expect(posted()).toHaveLength(0);
      await userEvent.type(name, "Gym");
      expect(name).not.toHaveAttribute("aria-invalid");
    });

    it("needs the dates for a schedule of specific dates", async () => {
      await open();
      await userEvent.selectOptions(screen.getByRole("combobox", { name: /How often/ }), "dates");
      await userEvent.type(screen.getByRole("textbox", { name: /Name/ }), "Property tax");
      await userEvent.type(screen.getByLabelText(/Amount/, AMOUNT), "2000");
      await userEvent.click(addButton());
      expect(screen.getByRole("textbox", { name: /Dates each year/ })).toHaveAccessibleDescription("List the dates, like Apr 15, Oct 15.");
      expect(posted()).toHaveLength(0);
    });

    it("can't be sent twice: Add is disabled and says Adding… while the request is out", async () => {
      let done!: (v: { linked: number }) => void;
      await open({});
      vi.mocked(api).mockImplementation(async (path: string, opts?: { method?: string }) => {
        if (path === "/api/recurring" && opts?.method === "POST") return new Promise((res) => { done = res as typeof done; }) as never;
        return (path === "/api/accounts" ? accounts : []) as never;
      });
      await userEvent.type(screen.getByRole("textbox", { name: /Name/ }), "Gym");
      await userEvent.type(screen.getByLabelText(/Amount/, AMOUNT), "30");
      const btn = addButton();
      await userEvent.dblClick(btn);
      expect(posted()).toHaveLength(1);
      expect(addButton()).toBeDisabled();
      expect(addButton()).toHaveTextContent("Adding…");
      done({ linked: 0 });
      await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Added"));
      await waitFor(() => expect(addButton()).toBeEnabled());
    });

    it("shows a server error in a toast and lets you try again", async () => {
      await open();
      vi.mocked(api).mockImplementation(async (path: string, opts?: { method?: string }) => {
        if (path === "/api/recurring" && opts?.method === "POST") throw new Error("Name, account and frequency are required");
        return [] as never;
      });
      await userEvent.type(screen.getByRole("textbox", { name: /Name/ }), "Gym");
      await userEvent.type(screen.getByLabelText(/Amount/, AMOUNT), "30");
      await userEvent.click(addButton());
      await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Name, account and frequency are required"));
      expect(addButton()).toBeEnabled();
    });
  });

  describe("suggestions", () => {
    const form = () => within(screen.getByRole("heading", { name: "Add a recurring item" }).closest<HTMLElement>("section")!);
    const posts = (path: string) => vi.mocked(api).mock.calls.filter((c) => c[0] === path && (c[1] as { method?: string } | undefined)?.method === "POST");

    // What looks recurring is listed at once, in its own card.
    const showSpotted = async () => { await screen.findByRole("heading", { name: "Looks recurring" }); };

    it("lists what looks recurring in a card of its own, above Money in and Money out, with Add, Edit first and Not recurring", async () => {
      serve([item()], [suggestion(), suggestion({ key: "a1|acme|biweekly", name: "Acme Payroll", amount: 3100, frequency: "biweekly" })]);
      render(Recurring);
      const card = (await screen.findByRole("heading", { name: "Looks recurring" })).closest("section")!;
      expect(within(card).getByText("Netflix")).toBeInTheDocument();
      expect(within(card).getByText("Acme Payroll")).toBeInTheDocument();
      expect(within(card).getByRole("button", { name: "Add Netflix" })).toBeInTheDocument();
      expect(within(card).getByRole("button", { name: "Edit Netflix first" })).toBeInTheDocument();
      expect(within(card).getByRole("button", { name: "Netflix is not recurring" })).toBeInTheDocument();
      expect(card).toHaveClass("opacity-80");
      expect(card.compareDocumentPosition(screen.getByRole("region", { name: "Money out" })) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    });

    it("says when nothing new looks recurring", async () => {
      serve([item()], []);
      render(Recurring);
      const card = (await screen.findByRole("heading", { name: "Looks recurring" })).closest("section")!;
      expect(within(card).getByText("Nothing new looks recurring in your history.")).toBeInTheDocument();
    });

    it("says how often in words, and the range when the amounts vary", async () => {
      serve([], [suggestion({ amount: -13.5, amount_low: 12.49, amount_high: 15.49 }), suggestion({ key: "a1|acme|biweekly", name: "Acme Payroll", amount: 3100, amount_low: 3100, amount_high: 3100, frequency: "biweekly" })]);
      render(Recurring);
      expect(await screen.findByText("every 2 weeks · 6× · last Mar 5")).toBeInTheDocument();
      expect(screen.getByText("−$12–$15")).toBeInTheDocument();
      expect(screen.getByText("+$3,100.00")).toHaveClass("text-good");
    });

    it("adds one as it is with one click, and Undo removes it", async () => {
      let added = false;
      serve([], [suggestion()], { "/api/recurring/9": { ok: true } });
      const base = vi.mocked(api).getMockImplementation()!;
      vi.mocked(api).mockImplementation(async (path: string, opts?: { method?: string }) => {
        if (path === "/api/recurring" && opts?.method === "POST") { added = true; return { id: 9, linked: 6 } as never; }
        if (path === "/api/recurring" && !opts?.method) return (added ? [item({ id: 9, name: "Netflix", amount: -15.49 })] : []) as never;
        return base(path, opts as never);
      });
      render(Recurring);
      await userEvent.click(await screen.findByRole("button", { name: "Add Netflix" }));
      expect((posts("/api/recurring")[0][1] as { body: unknown }).body).toMatchObject({ name: "Netflix", account_id: "a1", amount: -15.49, frequency: "monthly", anchor_date: "2026-03-05", match: "NETFLIX", amount_mode: "fixed", active: 1 });
      expect(await within(await screen.findByRole("region", { name: "Money out" })).findByText("Netflix")).toBeInTheDocument();
      const [msg, opts] = vi.mocked(toast).mock.calls.at(-1)! as unknown as [string, { action: { onClick: () => Promise<void> } }];
      expect(msg).toBe("Added Netflix · matched 6");
      added = false;
      await opts.action.onClick();
      expect(api).toHaveBeenCalledWith("/api/recurring/9", { method: "DELETE" });
      await waitFor(() => expect(screen.queryByRole("region", { name: "Money out" })).not.toBeInTheDocument());
    });

    it("shows the error when adding one fails, and keeps it", async () => {
      serve([], [suggestion()]);
      const base = vi.mocked(api).getMockImplementation()!;
      vi.mocked(api).mockImplementation(async (path: string, opts?: { method?: string }) => {
        if (path === "/api/recurring" && opts?.method === "POST") throw new Error("Boom");
        return base(path, opts as never);
      });
      render(Recurring);
      await userEvent.click(await screen.findByRole("button", { name: "Add Netflix" }));
      await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Boom"));
      expect(screen.getByText("Netflix")).toBeInTheDocument();
    });

    it("lists what's spotted in your history, and Edit first fills the form to adjust rather than adding at once", async () => {
      serve([item()], [suggestion()]);
      render(Recurring);
      await showSpotted();
      expect(await screen.findByText("Netflix")).toBeInTheDocument();
      expect(screen.getByText("monthly · 6× · last Mar 5")).toBeInTheDocument();
      expect(screen.queryByRole("heading", { name: "Add a recurring item" })).not.toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: "Edit Netflix first" }));
      expect(await screen.findByRole("heading", { name: "Add a recurring item" })).toBeInTheDocument();
      expect(form().getByRole("textbox", { name: /Name/ })).toHaveValue("Netflix");
      expect(form().getByLabelText(/Amount/, AMOUNT)).toHaveValue("15.49");
      expect(form().getByRole("radio", { name: "Money out" })).toBeChecked();
      expect(form().getByLabelText(/A scheduled date/)).toHaveValue("2026-03-05");
      expect(form().getByRole("textbox", { name: /Merchant text/ })).toHaveValue("NETFLIX");
      expect(posts("/api/recurring")).toHaveLength(0);
      await userEvent.clear(form().getByRole("textbox", { name: /Name/ }));
      await userEvent.type(form().getByRole("textbox", { name: /Name/ }), "Streaming");
      await userEvent.click(form().getByRole("button", { name: "Add" }));
      await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Added"));
      expect((posts("/api/recurring")[0][1] as { body: unknown }).body).toMatchObject({ name: "Streaming", match: "NETFLIX", amount: -15.49, frequency: "monthly", anchor_date: "2026-03-05" });
    });

    it("prefills a paycheck as money in", async () => {
      serve([item()], [suggestion({ key: "a1|acme|biweekly", name: "Acme Payroll", amount: 3100, frequency: "biweekly" })]);
      render(Recurring);
      await showSpotted();
      await userEvent.click(await screen.findByRole("button", { name: "Edit Acme Payroll first" }));
      expect(await form().findByRole("radio", { name: "Money in" })).toBeChecked();
      expect(form().getByLabelText(/Amount/, AMOUNT)).toHaveValue("3100");
    });

    it("dismisses a suggestion with Not recurring, and it stays gone", async () => {
      serve([item()], [suggestion(), suggestion({ key: "a1|gym|monthly", name: "Gym", match: "GYM" })]);
      render(Recurring);
      await showSpotted();
      await userEvent.click(await screen.findByRole("button", { name: "Netflix is not recurring" }));
      await waitFor(() => expect(screen.queryByText("Netflix")).not.toBeInTheDocument());
      expect(screen.getByText("Gym")).toBeInTheDocument();
      expect(posts("/api/recurring/suggestions/dismiss")[0][1]).toMatchObject({ method: "POST", body: { key: "a1|netflix|monthly" } });
    });

    it("offers a dismissed suggestion back: N dismissed · Show lists them, Restore brings one back", async () => {
      let restored = false;
      const hulu = suggestion({ key: "a1|hulu|monthly", name: "Hulu", match: "hulu" });
      vi.mocked(api).mockImplementation(async (path: string, opts?: { method?: string }) => {
        if (path === "/api/accounts") return accounts as never;
        if (path === "/api/recurring" && !opts?.method) return [item()] as never;
        if (path === "/api/recurring/suggestions") return (restored ? [hulu] : []) as never;
        if (path === "/api/recurring/suggestions/dismissed") return (restored ? [] : [gone(), gone({ key: "a1|gym|weekly", match: "gym", name: "Gym", frequency: "weekly" })]) as never;
        if (path === "/api/recurring/suggestions/restore") { restored = true; return { ok: true } as never; }
        return {} as never;
      });
      render(Recurring);
      expect(await screen.findByText("2 dismissed ·")).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Restore hulu" })).not.toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: "Show" }));
      expect(screen.getByText("monthly · Checking")).toBeInTheDocument();
      expect(screen.getByText("weekly · Checking")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Restore Gym" })).toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: "Restore hulu" }));
      expect(await screen.findByText("Hulu")).toBeInTheDocument();
      expect(posts("/api/recurring/suggestions/restore")[0][1]).toMatchObject({ body: { key: "a1|hulu|monthly" } });
      expect(toast.success).toHaveBeenCalledWith("hulu can be suggested again");
      expect(screen.queryByText(/dismissed ·/)).not.toBeInTheDocument();
    });

    it("lists a suggestion you just dismissed, ready to restore", async () => {
      serve([item()], [suggestion()]);
      render(Recurring);
      await showSpotted();
      await userEvent.click(await screen.findByRole("button", { name: "Netflix is not recurring" }));
      expect(await screen.findByText("1 dismissed ·")).toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: "Show" }));
      expect(screen.getByRole("button", { name: "Restore Netflix" })).toBeInTheDocument();
    });

    it("says nothing when none are dismissed", async () => {
      serve([item()], [suggestion()]);
      render(Recurring);
      await showSpotted();
      await screen.findByText("Netflix");
      expect(screen.queryByText(/dismissed/)).not.toBeInTheDocument();
    });

    it("keeps a dismissed suggestion listed when restoring it fails", async () => {
      serve([item()], [], { "/api/recurring/suggestions/dismissed": [gone()] });
      render(Recurring);
      await userEvent.click(await screen.findByRole("button", { name: "Show" }));
      vi.mocked(api).mockRejectedValueOnce(new Error("Boom"));
      await userEvent.click(screen.getByRole("button", { name: "Restore hulu" }));
      await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Boom"));
      expect(screen.getByRole("button", { name: "Restore hulu" })).toBeInTheDocument();
    });

    it("keeps a suggestion when dismissing it fails", async () => {
      serve([item()], [suggestion()]);
      render(Recurring);
      await showSpotted();
      await screen.findByText("Netflix");
      vi.mocked(api).mockRejectedValueOnce(new Error("Boom"));
      await userEvent.click(screen.getByRole("button", { name: "Netflix is not recurring" }));
      await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Boom"));
      expect(screen.getByText("Netflix")).toBeInTheDocument();
    });

    it("puts suggestions above the add form when there are no items", async () => {
      serve([], [suggestion()]);
      render(Recurring);
      const spotted = await screen.findByRole("heading", { name: "Looks recurring" });
      const adding = screen.getByRole("heading", { name: "Add a recurring item" });
      expect(spotted.compareDocumentPosition(adding) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    });

    it("doesn't look for any when no bank is connected", async () => {
      app.state = { connected: false };
      serve([item()], [suggestion()]);
      render(Recurring);
      await screen.findByText("Rent");
      expect(api).not.toHaveBeenCalledWith("/api/recurring/suggestions");
      expect(screen.queryByRole("heading", { name: "Looks recurring" })).not.toBeInTheDocument();
    });

    it("goes on without them when they can't be looked up, and its card says so with Retry", async () => {
      let fail = true;
      serve([item()], [suggestion()]);
      const base = vi.mocked(api).getMockImplementation()!;
      vi.mocked(api).mockImplementation(async (path: string, opts?: { method?: string }) => {
        if (path.startsWith("/api/recurring/suggestions") && fail) throw new Error("Boom");
        return base(path, opts as never);
      });
      render(Recurring);
      expect(await screen.findByText("Rent")).toBeInTheDocument();
      expect(await screen.findByText(/Couldn’t look through your history/)).toBeInTheDocument();
      expect(screen.queryByText("Netflix")).not.toBeInTheDocument();
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
      fail = false;
      await userEvent.click(screen.getByRole("button", { name: "Retry" }));
      expect(await screen.findByText("Netflix")).toBeInTheDocument();
      expect(screen.queryByText(/Couldn’t look through your history/)).not.toBeInTheDocument();
    });
  });

  it("shows a list-shaped placeholder while loading", async () => {
    let done!: (v: never) => void;
    serve([item()]);
    const base = vi.mocked(api).getMockImplementation()!;
    vi.mocked(api).mockImplementation(async (path: string, opts?: { method?: string }) =>
      path === "/api/recurring" ? new Promise((res) => { done = res; }) : base(path, opts as never));
    render(Recurring);
    expect(screen.getByRole("status", { name: "Loading recurring items" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Recurring");
    done([item()] as never);
    expect(await screen.findByText("Rent")).toBeInTheDocument();
    expect(screen.queryByRole("status", { name: "Loading recurring items" })).not.toBeInTheDocument();
  });

  it("says when loading fails, and Retry loads this page again", async () => {
    let fail = true;
    serve([item()]);
    const base = vi.mocked(api).getMockImplementation()!;
    vi.mocked(api).mockImplementation(async (path: string, opts?: { method?: string }) => {
      if (path === "/api/recurring" && fail) throw new Error("Boom");
      return base(path, opts as never);
    });
    render(Recurring);
    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn’t load your recurring items.");
    expect(screen.queryByText(/Boom/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add" })).not.toBeInTheDocument();
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Rent")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("works without a bank: your items and Add, with a line saying what a bank adds", async () => {
    app.state = { connected: false };
    serve([item()]);
    render(Recurring);
    expect(await screen.findByText("Rent")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Add" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Connect a bank" })).toHaveAttribute("href", "#accounts/connections");
  });

  describe("an item", () => {
    it("opens into its fields, and saves a change to one of them", async () => {
      serve([item()], [], { "/api/recurring/1": { linked: 2 } });
      render(Recurring);
      await userEvent.click(await screen.findByText("Rent"));
      const name = screen.getAllByRole("textbox", { name: /Name/ })[0];
      await userEvent.clear(name);
      await userEvent.type(name, "Apartment");
      await userEvent.tab();
      await waitFor(() => expect(toast).toHaveBeenCalledWith("Saved · matched 2 more"));
      const post = vi.mocked(api).mock.calls.find((c) => c[0] === "/api/recurring/1")!;
      expect(post[1]).toMatchObject({ method: "POST", body: { name: "Apartment", account_id: "a1", active: 1 } });
    });

    it("opens in a sheet over the list, not inline, and the sheet closes with Escape", async () => {
      serve([item()]);
      render(Recurring);
      const row = await screen.findByRole("button", { name: /^Rent/ });
      expect(row).toHaveAttribute("aria-expanded", "false");
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
      await userEvent.click(row);
      const sheet = await screen.findByRole("dialog", { name: "Rent" });
      expect(within(sheet).getByRole("textbox", { name: /Name/ })).toHaveValue("Rent");
      expect(within(sheet).getByRole("button", { name: "Pause" })).toBeInTheDocument();
      expect(row.closest("[data-recurring]")!.contains(sheet)).toBe(false);
      await closeSheet();
    });

    it("doesn't save a schedule of specific dates until the dates are filled in, and says so rather than flashing Saved", async () => {
      serve([item()]);
      render(Recurring);
      await userEvent.click(await screen.findByText("Rent"));
      const freq = screen.getAllByRole("combobox", { name: /How often/ })[0];
      await userEvent.selectOptions(freq, "dates");
      expect(api).not.toHaveBeenCalledWith("/api/recurring/1", expect.anything());
      await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Not saved yet. List the dates, like Apr 15, Oct 15."));
      const dates = screen.getByRole("textbox", { name: /Dates each year/ });
      expect(dates).toHaveFocus();
      expect(dates).toHaveAttribute("aria-invalid", "true");
      expect(freq.closest("label")).not.toHaveClass("just-saved");
    });

    const posts = (path: string) => vi.mocked(api).mock.calls.filter((c) => c[0] === path && (c[1] as { method?: string } | undefined)?.method);
    const undoLast = async () => {
      const [, opts] = vi.mocked(toast).mock.calls.at(-1)! as unknown as [string, { action: { onClick: () => Promise<void> } }];
      await opts.action.onClick();
    };

    it("labels its date as the one it repeats from, and says when it's next due beside it", async () => {
      serve([item({ anchor_date: "2025-12-01", next_date: "2026-04-01" })]);
      render(Recurring);
      await userEvent.click(await screen.findByText("Rent"));
      expect(screen.getByLabelText(/A scheduled date/)).toHaveValue("2025-12-01");
      expect(screen.getByText(/^Next: Apr.1$/)).toBeInTheDocument();
    });

    it("pauses with a button, says Paused, and Undo resumes it", async () => {
      serve([item()], [], { "/api/recurring/1": { linked: 0 } });
      render(Recurring);
      await userEvent.click(await screen.findByText("Rent"));
      await userEvent.click(screen.getByRole("button", { name: "Pause" }));
      await waitFor(() => expect(posts("/api/recurring/1")).toHaveLength(1));
      expect(posts("/api/recurring/1")[0][1]).toMatchObject({ body: { active: 0, name: "Rent" } });
      expect(screen.getByText("Paused")).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Skip the next one" })).not.toBeInTheDocument();
      expect(vi.mocked(toast).mock.calls.at(-1)![0]).toBe("Paused Rent");
      await undoLast();
      expect(posts("/api/recurring/1")[1][1]).toMatchObject({ body: { active: 1 } });
      expect(screen.queryByText("Paused")).not.toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Pause" })).toBeInTheDocument();
    });

    it("resumes a paused one", async () => {
      serve([item({ active: 0 })], [], { "/api/recurring/1": { linked: 0 } });
      render(Recurring);
      await userEvent.click(await screen.findByText("Rent"));
      await userEvent.click(screen.getByRole("button", { name: "Resume" }));
      await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Rent is back in the forecast"));
      expect(posts("/api/recurring/1")[0][1]).toMatchObject({ body: { active: 1 } });
      expect(screen.queryByText("Paused")).not.toBeInTheDocument();
    });

    it("stays active when pausing fails", async () => {
      serve([item()]);
      render(Recurring);
      await userEvent.click(await screen.findByText("Rent"));
      vi.mocked(api).mockRejectedValueOnce(new Error("Offline"));
      await userEvent.click(screen.getByRole("button", { name: "Pause" }));
      await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Offline"));
      expect(screen.queryByText("Paused")).not.toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Pause" })).toBeEnabled();
    });

    it("skips the next one only, as a $0 for that date, and Undo takes it back", async () => {
      let skipped = false;
      serve([item()], [], { "/api/overrides": { ok: true } });
      const base = vi.mocked(api).getMockImplementation()!;
      vi.mocked(api).mockImplementation(async (path: string, opts?: { method?: string }) => {
        if (path === "/api/overrides") skipped = opts?.method === "POST";
        if (path === "/api/recurring" && !opts?.method) return [skipped ? item({ next_date: "2026-05-01", skipped: ["2026-04-01"] }) : item()] as never;
        return base(path, opts as never);
      });
      render(Recurring);
      await userEvent.click(await screen.findByText("Rent"));
      await userEvent.click(screen.getByRole("button", { name: "Skip the next one" }));
      expect(api).toHaveBeenCalledWith("/api/overrides", { method: "POST", body: { key: "rec:1:2026-04-01", amount: 0 } });
      expect(await screen.findByText(/^Skipping Apr.1 ·/)).toBeInTheDocument();
      expect(screen.getByText(/^monthly · next May.1$/)).toBeInTheDocument();
      expect(vi.mocked(toast).mock.calls.at(-1)![0]).toBe("Skipped Rent on Apr\u00a01");
      await undoLast();
      expect(api).toHaveBeenCalledWith("/api/overrides", { method: "DELETE", body: { key: "rec:1:2026-04-01" } });
      await waitFor(() => expect(screen.queryByText(/^Skipping/)).not.toBeInTheDocument());
    });

    it("puts a skipped date back", async () => {
      serve([item({ next_date: "2026-05-01", skipped: ["2026-04-01"] })], [], { "/api/overrides": { ok: true } });
      render(Recurring);
      await userEvent.click(await screen.findByText("Rent"));
      await userEvent.click(screen.getByRole("button", { name: "Put it back" }));
      expect(api).toHaveBeenCalledWith("/api/overrides", { method: "DELETE", body: { key: "rec:1:2026-04-01" } });
      await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Apr\u00a01 is back in the forecast"));
    });

    it("says so when skipping fails", async () => {
      serve([item()]);
      render(Recurring);
      await userEvent.click(await screen.findByText("Rent"));
      vi.mocked(api).mockRejectedValueOnce(new Error("Offline"));
      await userEvent.click(screen.getByRole("button", { name: "Skip the next one" }));
      await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Offline"));
    });

    it("saves an end date, won't save one before it starts, and clears it", async () => {
      serve([item()], [], { "/api/recurring/1": { linked: 0 } });
      render(Recurring);
      await userEvent.click(await screen.findByText("Rent"));
      const ends = screen.getByLabelText("Ends on");
      await userEvent.type(ends, "2026-12-31");
      await userEvent.tab();
      await waitFor(() => expect(posts("/api/recurring/1")).toHaveLength(1));
      expect(posts("/api/recurring/1")[0][1]).toMatchObject({ body: { end_date: "2026-12-31" } });
      await fireEvent.input(ends, { target: { value: "2026-01-01" } });
      await fireEvent.change(ends);
      await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Not saved yet. It ends before it starts."));
      expect(ends).toHaveAttribute("aria-invalid", "true");
      expect(posts("/api/recurring/1")).toHaveLength(1);
      await userEvent.click(screen.getByRole("button", { name: "Clear the end date" }));
      await waitFor(() => expect(posts("/api/recurring/1")).toHaveLength(2));
      expect(posts("/api/recurring/1")[1][1]).toMatchObject({ body: { end_date: "" } });
      expect(ends).toHaveValue("");
    });

    it("saves the category its linked transactions take when you pick one, and shows the one it has", async () => {
      serve([item({ category: "Housing" })], [], { "/api/recurring/1": { linked: 0 }, "/api/categories": [
        { name: "Housing", path: ["Housing"], depth: 0, top: "Housing" }, { name: "Utilities", path: ["Utilities"], depth: 0, top: "Utilities" }] });
      render(Recurring);
      await userEvent.click(await screen.findByText("Rent"));
      const pick = await screen.findByRole("combobox", { name: /^Category(:|$)/ });
      expect(pick).toHaveTextContent("Housing");
      await userEvent.click(pick);
      await userEvent.click(await screen.findByRole("option", { name: "Utilities" }));
      await waitFor(() => expect(posts("/api/recurring/1")).toHaveLength(1));
      expect(posts("/api/recurring/1")[0][1]).toMatchObject({ body: { category: "Utilities" } });
    });

    it("can follow the average of the last 3 payments instead of a fixed amount the payments missed", async () => {
      serve([item({ amount: -80, suggested_amount: -87.4 })], [], { "/api/recurring/1": { linked: 0 } });
      render(Recurring);
      await userEvent.click(await screen.findByText("Rent"));
      await userEvent.click(screen.getByRole("button", { name: "Average of last 3" }));
      await waitFor(() => expect(posts("/api/recurring/1")).toHaveLength(1));
      expect(posts("/api/recurring/1")[0][1]).toMatchObject({ body: { amount_mode: "avg3", amount: -80 } });
      expect(screen.getByRole("combobox", { name: /Amount to forecast/ })).toHaveValue("avg3");
      expect(screen.queryByText(/The last payments were about/)).not.toBeInTheDocument();
    });

    it("shows money out or in by the sign of its amount, and the amount without it", async () => {
      serve([item(), item({ id: 2, name: "Paycheck", amount: 3000 })]);
      render(Recurring);
      await userEvent.click(await screen.findByText("Rent"));
      expect(screen.getByLabelText(/Amount/, AMOUNT)).toHaveValue("1500");
      expect(screen.getByRole("radio", { name: "Money out" })).toBeChecked();
      await closeSheet();
      await userEvent.click(screen.getByText("Paycheck"));
      expect(screen.getByLabelText(/Amount/, AMOUNT)).toHaveValue("3000");
      expect(screen.getByRole("radio", { name: "Money out" })).not.toBeChecked();
      expect(screen.getByRole("radio", { name: "Money in" })).toBeChecked();
    });

    it("saves the amount with its sign kept, and flipping money in or out saves the flipped amount", async () => {
      serve([item()], [], { "/api/recurring/1": { linked: 0 } });
      render(Recurring);
      await userEvent.click(await screen.findByText("Rent"));
      const amount = screen.getByLabelText(/Amount/, AMOUNT);
      await userEvent.clear(amount);
      await userEvent.type(amount, "1600");
      await userEvent.tab();
      await waitFor(() => expect(vi.mocked(api).mock.calls.filter((c) => c[0] === "/api/recurring/1")).toHaveLength(1));
      expect(vi.mocked(api).mock.calls.find((c) => c[0] === "/api/recurring/1")![1]).toMatchObject({ body: { amount: -1600 } });
      await userEvent.click(screen.getByRole("radio", { name: "Money in" }));
      await waitFor(() => expect(vi.mocked(api).mock.calls.filter((c) => c[0] === "/api/recurring/1")).toHaveLength(2));
      expect(vi.mocked(api).mock.calls.filter((c) => c[0] === "/api/recurring/1")[1][1]).toMatchObject({ body: { amount: 1600 } });
    });

    it("refreshes its summary and its group after a save", async () => {
      let saved = false;
      vi.mocked(api).mockImplementation(async (path: string, opts?: { method?: string }) => {
        if (path === "/api/accounts") return accounts as never;
        if (path === "/api/recurring/suggestions") return [] as never;
        if (path === "/api/recurring/1") { saved = true; return { linked: 0 } as never; }
        if (path === "/api/recurring" && !opts?.method) return [saved ? item({ amount: 1500, next_date: "2026-05-01", matched_count: 3 }) : item()] as never;
        return {} as never;
      });
      render(Recurring);
      await userEvent.click(await screen.findByText("Rent"));
      expect(within(screen.getByRole("region", { name: "Money out" })).getByText("−$1,500.00")).toBeInTheDocument();
      await userEvent.click(screen.getByRole("radio", { name: "Money in" }));
      expect(await within(await screen.findByRole("region", { name: "Money in" })).findByText("+$1,500.00")).toBeInTheDocument();
      expect(screen.queryByRole("region", { name: "Money out" })).not.toBeInTheDocument();
      expect(screen.getByText(/^monthly · next May.1 · 3 matched$/)).toBeInTheDocument();
    });

    it("offers the recent payments' amount when they all missed a fixed amount, and saves it when you take it", async () => {
      serve([item({ name: "Paycheck", amount: 5000, frequency: "semimonthly", dates: "15,31", suggested_amount: 2100.47 })], [], { "/api/recurring/1": { linked: 0 } });
      render(Recurring);
      await userEvent.click(await screen.findByText("Paycheck"));
      expect(screen.getByText("The last payments were about $2,100.47, not $5,000.00.")).toBeInTheDocument();
      expect(api).not.toHaveBeenCalledWith("/api/recurring/1", expect.anything());
      await userEvent.click(screen.getByRole("button", { name: "Use $2,100.47" }));
      await waitFor(() => expect(api).toHaveBeenCalledWith("/api/recurring/1", expect.objectContaining({ method: "POST", body: expect.objectContaining({ amount: 2100.47, amount_mode: "fixed" }) })));
      expect(screen.getByLabelText(/Amount/, AMOUNT)).toHaveValue("2100.47");
      expect(screen.queryByText(/The last payments were about/)).not.toBeInTheDocument();
    });

    it("shows the range where the server moved it with the new amount", async () => {
      serve([item({ name: "Paycheck", amount: 5000, frequency: "semimonthly", dates: "15,31", suggested_amount: 2100.47, amount_min: 3500, amount_max: 6500 })],
        [], { "/api/recurring/1": { linked: 1, amount_min: 1470, amount_max: 2730 } });
      render(Recurring);
      await userEvent.click(await screen.findByText("Paycheck"));
      expect(screen.getByLabelText("Smallest amount")).toHaveValue("3500");
      await userEvent.click(screen.getByRole("button", { name: "Use $2,100.47" }));
      await waitFor(() => expect(screen.getByLabelText("Smallest amount")).toHaveValue("1470"));
      expect(screen.getByLabelText("Largest amount")).toHaveValue("2730");
    });

    it("stops offering the amount once you type your own", async () => {
      serve([item({ name: "Paycheck", amount: 5000, frequency: "semimonthly", dates: "15,31", suggested_amount: 2100.47 })]);
      render(Recurring);
      await userEvent.click(await screen.findByText("Paycheck"));
      const amount = screen.getByLabelText(/Amount/, AMOUNT);
      await userEvent.clear(amount);
      await userEvent.type(amount, "2500");
      expect(screen.queryByText(/The last payments were about/)).not.toBeInTheDocument();
      await userEvent.clear(amount);
      await userEvent.type(amount, "5000");
      expect(screen.getByText("The last payments were about $2,100.47, not $5,000.00.")).toBeInTheDocument();
    });

    it("keeps offering the amount when saving it fails, with the old amount back", async () => {
      serve([item({ name: "Paycheck", amount: 5000, frequency: "semimonthly", dates: "15,31", suggested_amount: 2100.47 })]);
      render(Recurring);
      await userEvent.click(await screen.findByText("Paycheck"));
      vi.mocked(api).mockRejectedValueOnce(new Error("Offline"));
      await userEvent.click(screen.getByRole("button", { name: "Use $2,100.47" }));
      await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Offline"));
      expect(screen.getByLabelText(/Amount/, AMOUNT)).toHaveValue("5000");
      expect(screen.getByRole("button", { name: "Use $2,100.47" })).toBeInTheDocument();
    });

    it("saves an amount range, and says when its ends are the wrong way round", async () => {
      serve([item({ name: "Paycheck", amount: 5000, amount_min: 3500, amount_max: 6500 })]);
      render(Recurring);
      await userEvent.click(await screen.findByText("Paycheck"));
      const lo = screen.getAllByLabelText("Smallest amount")[0], hi = screen.getAllByLabelText("Largest amount")[0];
      expect(lo).toHaveValue("3500");
      expect(hi).toHaveAccessibleDescription("Leave blank to match any amount with the text.");
      await userEvent.clear(lo);
      await userEvent.type(lo, "1500");
      await userEvent.tab();
      await waitFor(() => expect(api).toHaveBeenCalledWith("/api/recurring/1", expect.objectContaining({ body: expect.objectContaining({ amount_min: 1500, amount_max: 6500 }) })));
      vi.mocked(api).mockClear();
      await userEvent.clear(hi);
      await userEvent.type(hi, "1000");
      await userEvent.tab();
      await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Not saved yet. The largest amount is smaller than the smallest."));
      expect(hi).toHaveAttribute("aria-invalid", "true");
      expect(api).not.toHaveBeenCalledWith("/api/recurring/1", expect.anything());
      await userEvent.clear(hi);
      await userEvent.tab();
      await waitFor(() => expect(api).toHaveBeenCalledWith("/api/recurring/1", expect.objectContaining({ body: expect.objectContaining({ amount_min: 1500, amount_max: null }) })));
    });

    it("keeps several merchant texts, one per line", async () => {
      serve([item({ name: "Paycheck", amount: 5000, match: "acme" })]);
      render(Recurring);
      await userEvent.click(await screen.findByText("Paycheck"));
      const texts = screen.getAllByRole("textbox", { name: "Merchant text" })[0];
      await userEvent.type(texts, "{Enter}online transfer from savings");
      await userEvent.tab();
      await waitFor(() => expect(api).toHaveBeenCalledWith("/api/recurring/1", expect.objectContaining({ body: expect.objectContaining({ match: "acme\nonline transfer from savings" }) })));
    });

    it("doesn't offer an amount when there's no suggestion, or the amount already follows the payments", async () => {
      serve([item(), item({ id: 2, name: "Electric", amount_mode: "avg3", suggested_amount: -80 })]);
      render(Recurring);
      await userEvent.click(await screen.findByText("Rent"));
      expect(screen.queryByText(/The last payments were about/)).not.toBeInTheDocument();
      await closeSheet();
      await userEvent.click(screen.getByText("Electric"));
      expect(screen.queryByText(/The last payments were about/)).not.toBeInTheDocument();
    });

    it("removes an item after a confirmation that says what it does, then reloads the page", async () => {
      serve([item({ matched_count: 14 })]);
      render(Recurring);
      await userEvent.click(await screen.findByText("Rent"));
      await userEvent.click(screen.getByRole("button", { name: "Remove" }));
      const confirm = await screen.findByRole("dialog", { name: "Remove Rent?" });
      expect(confirm).toHaveTextContent("This unlinks 14 matched transactions; they stay in your history.");
      expect(api).not.toHaveBeenCalledWith("/api/recurring/1", { method: "DELETE" });
      await userEvent.click(within(confirm).getByRole("button", { name: "Remove" }));
      await waitFor(() => expect(api).toHaveBeenCalledWith("/api/recurring/1", { method: "DELETE" }));
      await waitFor(() => expect(toast).toHaveBeenCalledWith("Removed"));
      await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
      await waitFor(() => expect(document.body.style.pointerEvents).not.toBe("none"));
    });

    it("keeps the item when the confirmation is cancelled, and says so when nothing is linked", async () => {
      serve([item({ matched_count: 0 })]);
      render(Recurring);
      await userEvent.click(await screen.findByText("Rent"));
      await userEvent.click(screen.getByRole("button", { name: "Remove" }));
      const confirm = await screen.findByRole("dialog", { name: "Remove Rent?" });
      expect(confirm).toHaveTextContent("No transactions are linked to it.");
      await userEvent.click(within(confirm).getByRole("button", { name: "Cancel" }));
      await waitFor(() => expect(screen.queryByRole("dialog", { name: "Remove Rent?" })).not.toBeInTheDocument());
      expect(api).not.toHaveBeenCalledWith("/api/recurring/1", { method: "DELETE" });
    });

    it("shows the transactions it matched, and hides them again", async () => {
      serve([item({ matched_count: 3 })], [], { "/api/transactions?recurring=1&limit=50": { items: [
        { id: "t1", posted: "2026-03-01", description: "RENT PAYMENT", amount: -1500, recurring_linked_by: "you" },
        { id: "t2", posted: "2026-02-01", description: "RENT PMT", amount: -1500, recurring_linked_by: "auto" },
        { id: "t3", posted: "2026-01-01", description: "OLD RENT", amount: -1500, recurring_linked_by: null }] } });
      render(Recurring);
      await userEvent.click(await screen.findByText("Rent"));
      await userEvent.click(screen.getByRole("button", { name: "Show matched transactions" }));
      expect(await screen.findByText("RENT PAYMENT")).toBeInTheDocument();
      const rows = within(screen.getByRole("dialog")).getAllByRole("row");   // (the calendar has rows of its own)
      expect(rows.map((r) => r.textContent)).toEqual([expect.stringContaining("RENT PAYMENTlinked by you"),
        expect.stringContaining("RENT PMTmatched automatically"), expect.stringMatching(/OLD RENT-?\$1,500/)]);
      await userEvent.click(screen.getByRole("button", { name: "Hide matched transactions" }));
      expect(screen.queryByText("RENT PAYMENT")).not.toBeInTheDocument();
    });

    it("says when there are no matched transactions to show", async () => {
      serve([item({ matched_count: 1 })], [], { "/api/transactions?recurring=1&limit=50": { items: [] } });
      render(Recurring);
      await userEvent.click(await screen.findByText("Rent"));
      await userEvent.click(screen.getByRole("button", { name: "Show matched transactions" }));
      expect(await screen.findByText("No matched transactions.")).toBeInTheDocument();
    });
  });

  // Next 30 days and the calendar: the Dashboard's Coming up (comingUp) from the same forecast, cut at a day, read-only.
  describe("what's coming", () => {
    const fev = (date: string, name: string, amount: number, extra: Partial<ForecastEvent & { late_from?: string }> = {}): ForecastEvent =>
      ({ date, name, amount, kind: "recurring", key: `rec:${name}:${date}`, ...extra });
    // Today is Mar 20 (the fake clock); 30 days on is Apr 19.
    const forecast = (): Overview => ({ ...emptyForecast(), today: "2026-03-20", low: { date: "2026-04-01", balance: 40 },
      events: [
        fev("2026-03-20", "Water", -40, { recurring_id: 2, late_from: "2026-03-17" }),
        fev("2026-03-25", "Visa statement", -723.76, { kind: "card", key: "card:v:2026-03-25", estimated: true }),
        fev("2026-03-27", "Paycheck", 3150, { recurring_id: 3 }),
        fev("2026-03-30", "Gym", 0, { recurring_id: 4, overridden: true, original_amount: -45 }),
        fev("2026-04-01", "Rent", -1500, { recurring_id: 1 }),
        fev("2026-04-25", "Insurance", -600, { recurring_id: 5 }),
      ],
      fees: [fev("2026-03-28", "Gold annual fee", -325, { kind: "fee", key: undefined, account: "Gold", paid_on: "2026-04-25" })] }) as unknown as Overview;
    const items = () => [item(), item({ id: 2, name: "Water", amount: -40 }), item({ id: 3, name: "Paycheck", amount: 3150 }), item({ id: 4, name: "Gym", amount: -45 }),
      item({ id: 5, name: "Insurance", amount: -600, frequency: "quarterly" })];
    const serveWith = (fc: () => unknown) => {
      serve(items());
      const base = vi.mocked(api).getMockImplementation()!;
      vi.mocked(api).mockImplementation(async (path: string, opts?: { method?: string }) => path.startsWith("/api/overview") ? fc() as never : base(path, opts as never));
    };
    const nextCard = async () => (await screen.findByRole("heading", { name: "Next 30 days" })).closest("section")!;
    const names = (el: HTMLElement) => [...el.querySelectorAll("[data-projected], .relative.flex.flex-wrap")].map((r) => r.querySelector(".truncate")?.textContent);

    it("lists the next 30 days exactly as the Dashboard's Coming up has them, read-only", async () => {
      serveWith(forecast);
      render(Recurring);
      const card = await nextCard();
      await within(card).findByText("Water");
      const expected = comingUp(forecast(), { until: "2026-04-19" }).map((e) => e.name);
      expect(expected).toEqual(["Water", "Visa statement", "Paycheck", "Gold annual fee", "Gym", "Rent"]);
      expect(names(card)).toEqual(expected);
      expect(within(card).queryByText("Insurance")).not.toBeInTheDocument();   // after the 30 days: it's in Money out
      expect(within(screen.getByRole("region", { name: "Money out" })).getByText("Insurance")).toBeInTheDocument();
      expect(within(card).getByText("late")).toBeInTheDocument();
      expect(within(card).getByText("skipped")).toBeInTheDocument();
      expect(within(card).getByText("Lowest point")).toBeInTheDocument();
      expect(within(card).getByText(/paid with its Apr.25 payment/)).toBeInTheDocument();
      expect(within(card).queryByRole("button", { name: /Change this amount|reset/ })).not.toBeInTheDocument();
      expect(within(card).queryByRole("link")).not.toBeInTheDocument();
      expect(api).toHaveBeenCalledWith("/api/overview?days=90");
    });

    it("opens an item's sheet from its name in Next 30 days", async () => {
      serveWith(forecast);
      render(Recurring);
      const card = await nextCard();
      await userEvent.click(await within(card).findByRole("button", { name: "Rent" }));
      expect(await screen.findByRole("dialog", { name: "Rent" })).toBeInTheDocument();
      await closeSheet();
    });

    it("heads the calendar with what its days take out of cash, to the cent, and marks each day by more than colour", async () => {
      serveWith(forecast);
      render(Recurring);
      const cal = await screen.findByTestId("recurring-calendar");
      const march = forecast().events.concat(forecast().fees!).filter((e) => e.date.startsWith("2026-03"));
      const cents = outCents(march);
      expect(cents).toBe(4000 + 72376);   // the fee is in the card's statement; Gym is skipped; Paycheck is money in
      expect(within(cal).getByRole("heading", { name: `March · ${fmt0(cents / 100)} out` })).toBeInTheDocument();
      expect(within(cal).getByText(/Still to come, Mar.20–Mar.31/)).toBeInTheDocument();
      // Every event counted is listed on its day, by name and amount.
      for (const e of march) expect(within(cal).getByRole("button", { name: new RegExp(`${e.name} [−+$]`) }).getAttribute("aria-label")).toContain(e.date.slice(8).replace(/^0/, ""));
      const today = within(cal).getByRole("button", { name: /^Friday, March 20, today: Water −\$40\.00, late$/ });
      expect(today.querySelector("[data-mark]")).toHaveAttribute("data-mark", "late");
      expect(today.querySelector("[data-mark]")).toHaveClass("border");   // a ring, not only a colour
      expect(within(cal).getByRole("button", { name: /March 25: Visa statement −\$723\.76$/ }).querySelector("[data-mark]")).toHaveAttribute("data-mark", "due");
      expect(within(cal).getByRole("button", { name: "Monday, March 2: nothing in the forecast" })).toBeInTheDocument();
    });

    it("moves between days with the arrow keys and lists the day's items, which open their sheet", async () => {
      serveWith(forecast);
      render(Recurring);
      const cal = await screen.findByTestId("recurring-calendar");
      const day = (n: number) => within(cal).getByRole("button", { name: new RegExp(`March ${n}\\b`) });
      expect(day(20)).toHaveAttribute("tabindex", "0");
      expect(day(21)).toHaveAttribute("tabindex", "-1");
      day(20).focus();
      await userEvent.keyboard("{ArrowRight}");
      expect(day(21)).toHaveFocus();
      await userEvent.keyboard("{ArrowDown}");
      expect(day(28)).toHaveFocus();
      expect(day(28).closest("[role=gridcell]")).toHaveAttribute("aria-selected", "true");
      await userEvent.keyboard("{Home}");
      expect(day(23)).toHaveFocus();
      await userEvent.keyboard("{ArrowRight}{ArrowRight}");
      expect(day(25)).toHaveFocus();
      expect(within(cal).getByRole("region", { name: /^On Mar.25$/ })).toHaveTextContent("Visa statement");
      await userEvent.keyboard("{End}{ArrowDown}{ArrowDown}");
      expect(day(31)).toHaveFocus();   // stays in the month
      day(20).focus();
      await userEvent.keyboard("{Enter}");
      await userEvent.click(within(within(cal).getByRole("region", { name: /^On Mar.20$/ })).getByRole("button", { name: "Water" }));
      expect(await screen.findByRole("dialog", { name: "Water" })).toBeInTheDocument();
      await closeSheet();
    });

    it("says when nothing is coming", async () => {
      serveWith(() => ({ ...emptyForecast(), today: "2026-03-20" }));
      render(Recurring);
      const card = await nextCard();
      expect(await within(card).findByText("Nothing in the forecast for the next 30 days.")).toBeInTheDocument();
      expect(within(screen.getByTestId("recurring-calendar")).getByRole("heading", { name: "March · $0 out" })).toBeInTheDocument();
    });

    it("says when the forecast can't load, without old lists, and Retry loads it again", async () => {
      let fail = true;
      serveWith(() => { if (fail) throw new Error("Boom"); return forecast(); });
      render(Recurring);
      const card = await nextCard();
      expect(await within(card).findByRole("alert")).toHaveTextContent("Couldn’t load what’s coming up.");
      expect(screen.queryByTestId("recurring-calendar")).not.toBeInTheDocument();
      expect(screen.getByRole("region", { name: "Money out" })).toBeInTheDocument();   // the items load on their own
      fail = false;
      await userEvent.click(within(card).getByRole("button", { name: "Retry" }));
      expect(await within(card).findByText("Water")).toBeInTheDocument();
      expect(within(card).queryByRole("alert")).not.toBeInTheDocument();
      expect(screen.getByTestId("recurring-calendar")).toBeInTheDocument();
    });

    it("ignores a forecast that answers after a newer one", async () => {
      let first!: (v: unknown) => void;
      let calls = 0;
      const missed = { key: "rec:2:2026-03-02", name: "Water", amount: -40, date: "2026-03-02", recurring_id: 2 };
      serve([item(), item({ id: 2, name: "Water", amount: -40, missed: [missed] })], [], { "/api/overrides": { ok: true } });
      const base = vi.mocked(api).getMockImplementation()!;
      vi.mocked(api).mockImplementation(async (path: string, opts?: { method?: string }) => {
        if (!path.startsWith("/api/overview")) return base(path, opts as never);
        calls++;
        if (calls === 1) return new Promise((res) => { first = res; }) as never;
        return { ...emptyForecast(), today: "2026-03-20", events: [fev("2026-03-22", "Newer", -10)] } as never;
      });
      render(Recurring);
      await userEvent.click(await screen.findByRole("button", { name: "Skip this one" }));   // what's expected changes: the forecast is asked again
      const card = await nextCard();
      expect(await within(card).findByText("Newer")).toBeInTheDocument();
      first({ ...emptyForecast(), today: "2026-03-20", events: [fev("2026-03-22", "Older", -10)] });
      await new Promise((r) => setTimeout(r, 20));
      expect(within(card).getByText("Newer")).toBeInTheDocument();
      expect(within(card).queryByText("Older")).not.toBeInTheDocument();
    });
  });

  // A page left open over midnight (here, over the 1st) moves on: the forecast, the items and how late things are.
  describe("over midnight", () => {
    beforeEach(() => { vi.useRealTimers(); vi.useFakeTimers({ toFake: ["Date", "setTimeout", "clearTimeout"], shouldAdvanceTime: true }); vi.setSystemTime(new Date(2026, 2, 31, 23, 59, 30)); });

    it("reads today again, so the lists and the calendar are the new day's and month's", async () => {
      serve([item({ id: 2, name: "Water", amount: -40, next_date: "2026-04-02" })]);
      const base = vi.mocked(api).getMockImplementation()!;
      vi.mocked(api).mockImplementation(async (path: string, opts?: { method?: string }) => path.startsWith("/api/overview")
        ? { ...emptyForecast(), today: isoDay(), events: [fev2(isoDay() === "2026-03-31" ? "2026-03-31" : "2026-04-01", isoDay() === "2026-03-31" ? "Yesterday’s" : "Today’s", -10)] } as never
        : base(path, opts as never));
      render(Recurring);
      const cal = await screen.findByTestId("recurring-calendar");
      expect(within(cal).getByRole("heading", { name: "March · $10 out" })).toBeInTheDocument();
      expect(screen.getByText("monthly · in 2 days")).toBeInTheDocument();
      const asked = vi.mocked(api).mock.calls.filter((c) => c[0] === "/api/recurring").length;
      await vi.advanceTimersByTimeAsync(32_000);
      expect(await within(screen.getByTestId("recurring-calendar")).findByRole("heading", { name: "April · $10 out" })).toBeInTheDocument();
      expect(within(screen.getByRole("heading", { name: "Next 30 days" }).closest("section")!).getByText("Today’s")).toBeInTheDocument();
      expect(screen.queryByText("Yesterday’s")).not.toBeInTheDocument();
      expect(await screen.findByText("monthly · tomorrow")).toBeInTheDocument();
      expect(vi.mocked(api).mock.calls.filter((c) => c[0] === "/api/recurring").length).toBe(asked + 1);
    });

    it("keeps asking while the server is still on yesterday, then stops once its day moves on", async () => {
      vi.useRealTimers(); vi.useFakeTimers({ toFake: ["Date", "setTimeout", "clearTimeout", "setInterval", "clearInterval"] });
      vi.setSystemTime(new Date(2026, 2, 31, 23, 59, 30));
      let serverDay = "2026-03-31";
      serve([item({ id: 2, name: "Water", amount: -40, next_date: "2026-04-02" })]);
      const base = vi.mocked(api).getMockImplementation()!;
      vi.mocked(api).mockImplementation(async (path: string, opts?: { method?: string }) => path.startsWith("/api/overview")
        ? { ...emptyForecast(), today: serverDay, events: [fev2(serverDay === "2026-03-31" ? "2026-03-31" : "2026-04-01", serverDay === "2026-03-31" ? "Yesterday’s" : "Today’s", -10)] } as never
        : base(path, opts as never));
      const overviews = () => vi.mocked(api).mock.calls.filter((c) => String(c[0]).startsWith("/api/overview")).length;
      render(Recurring);
      await vi.advanceTimersByTimeAsync(0);
      expect(within(await screen.findByTestId("recurring-calendar")).getByRole("heading", { name: "March · $10 out" })).toBeInTheDocument();
      await vi.advanceTimersByTimeAsync(32_000);   // the browser's midnight: the server still answers with the 31st
      expect(overviews()).toBe(2);
      expect(screen.getAllByText("Yesterday’s").length).toBeGreaterThan(0);
      await vi.advanceTimersByTimeAsync(60_000);
      expect(overviews()).toBe(3);
      serverDay = "2026-04-01";
      await vi.advanceTimersByTimeAsync(60_000);
      expect(overviews()).toBe(4);
      expect(await within(screen.getByTestId("recurring-calendar")).findByRole("heading", { name: "April · $10 out" })).toBeInTheDocument();
      expect(screen.queryByText("Yesterday’s")).not.toBeInTheDocument();
      await vi.advanceTimersByTimeAsync(300_000);   // the server has caught up: nothing is asked again
      expect(overviews()).toBe(4);
    });
  });
});

const fev2 = (date: string, name: string, amount: number): ForecastEvent => ({ date, name, amount, kind: "recurring", key: `rec:${name}:${date}` });

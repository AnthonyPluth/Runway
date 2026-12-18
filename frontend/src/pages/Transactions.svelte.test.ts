// @vitest-environment jsdom
import { render, screen, waitFor, within } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", () => ({ api: vi.fn(), newPage: vi.fn() }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn(), dismiss: vi.fn() }) }));

import { api } from "$lib/api";
import { app, route } from "$lib/app.svelte";
import { txFilters } from "$lib/filters.svelte";
import { pickCategory } from "../test/pick";
import { toast } from "svelte-sonner";
import { category, tx, txSplit } from "../test/fixtures";
import { accounts, lastList, none, resetTxPage, rows, serve, summary } from "../test/txPage";
import Transactions from "./Transactions.svelte";

beforeEach(resetTxPage);

const allActivity = async () => userEvent.click(await screen.findByRole("tab", { name: "All activity" }));

describe("Transactions page", () => {
  it("lists the transactions with their count, and the pills with To review's and Uncategorized's counts", async () => {
    serve(rows(), 2);
    render(Transactions);
    expect(await screen.findByText("Alpha")).toBeInTheDocument();
    const h1 = screen.getByRole("heading", { level: 1 });
    expect(h1).toHaveAccessibleName("Transactions");
    expect(summary()).toHaveTextContent("2 transactions · −$25.00 net");
    const pills = within(screen.getByRole("group", { name: "Show" }));
    expect(pills.getByRole("button", { name: "All" })).toHaveAttribute("aria-pressed", "true");
    expect(pills.getByRole("button", { name: "To review · 3" })).toHaveAttribute("aria-pressed", "false");
    expect(await pills.findByRole("button", { name: "Uncategorized · 2" })).toHaveAttribute("aria-pressed", "false");   // (the mock's total)
    expect(pills.getByRole("button", { name: "Has receipt" })).toHaveAttribute("aria-pressed", "false");
    expect(vi.mocked(api)).toHaveBeenCalledWith("/api/transactions?limit=1&offset=0&category=__none__&ignored=0");
    expect(lastList()).toContain("limit=100");
    expect(lastList()).not.toContain("review=1");
  });

  it("hides what's marked Ignore behind an \"N ignored · Show\" line, which Clear filters leaves alone", async () => {
    serve(rows(), 2, (path) => (path.startsWith("/api/transactions?") && path.includes("ignored=only") ? { items: [], total: 4 } : undefined));
    render(Transactions);
    await screen.findByText("Alpha");
    expect(lastList()).toContain("ignored=0");
    expect(await screen.findByText(/4 ignored/)).toBeInTheDocument();
    expect(screen.queryByRole("checkbox", { name: "Show ignored" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Show ignored transactions" }));
    await waitFor(() => expect(lastList()).not.toContain("ignored="));
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Account" }), "a1");
    await userEvent.click(await screen.findByRole("button", { name: "Clear filters" }));
    await waitFor(() => expect(lastList()).not.toContain("account=a1"));
    expect(lastList()).not.toContain("ignored=");
    expect(screen.getByRole("button", { name: "Hide ignored transactions" })).toHaveAttribute("aria-expanded", "true");
  });

  it("shows no ignored line when nothing is ignored", async () => {
    serve(rows(), 2, (path) => (path.includes("ignored=only") ? { items: [], total: 0 } : undefined));
    render(Transactions);
    await screen.findByText("Alpha");
    expect(screen.queryByText(/ignored/)).not.toBeInTheDocument();
  });

  it("still offers to show ignored transactions when they couldn't be counted", async () => {
    serve(rows(), 2, (path) => (path.includes("ignored=only") ? Promise.reject(new Error("offline")) : undefined));
    render(Transactions);
    await screen.findByText("Alpha");
    await waitFor(() => expect(summary()).toHaveTextContent("· Ignored Show"));
    await userEvent.click(screen.getByRole("button", { name: "Show ignored transactions" }));
    await waitFor(() => expect(lastList()).not.toContain("ignored="));
  });

  it("doesn't offer investment accounts in the account filter", async () => {
    serve();
    render(Transactions);
    await screen.findByText("Alpha");
    const opts = screen.getAllByRole("option").map((o) => o.textContent);
    expect(opts).toContain("Checking");
    expect(opts).not.toContain("Brokerage");
  });

  it("searches a moment after you stop typing", async () => {
    serve();
    render(Transactions);
    await screen.findByText("Alpha");
    await userEvent.type(screen.getByRole("searchbox", { name: "Search transactions" }), "blue");
    await waitFor(() => expect(lastList()).toContain("q=blue"));
    expect(txFilters.transactions.q).toBe("blue");
    expect(location.hash).toBe("#transactions?q=blue");
  });

  it("filters by account", async () => {
    serve();
    render(Transactions);
    await screen.findByText("Alpha");
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Account" }), "a1");
    await waitFor(() => expect(lastList()).toContain("account=a1"));
  });

  it("starts with a month filter set from elsewhere (a budget line), and clears it", async () => {
    Object.assign(txFilters.transactions, { from: "2026-03-01", to: "2026-03-31", scope: "budget", category: "Coffee" });
    serve();
    render(Transactions);
    expect(await screen.findByRole("button", { name: "Dates: March 2026 · Budget accounts" })).toBeInTheDocument();
    expect(lastList()).toContain("from=2026-03-01&to=2026-03-31&scope=budget");
    await userEvent.click(screen.getByRole("button", { name: "Show all dates" }));
    await waitFor(() => expect(lastList()).not.toContain("from="));
    expect(lastList()).not.toContain("scope=");
    expect(screen.getByRole("button", { name: "Dates: All dates" })).toBeInTheDocument();
  });

  it("asks you to connect a bank first, without the list or its filters", async () => {
    app.state = { connected: false };
    serve();
    render(Transactions);
    expect(screen.getByText("Connect a bank to see your transactions")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Connect a bank" })).toHaveAttribute("href", "#accounts/connections");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Transactions");
    expect(screen.queryByRole("group", { name: "Show" })).not.toBeInTheDocument();
    expect(screen.queryByRole("searchbox")).not.toBeInTheDocument();
  });

  it("says there are no transactions yet once a bank is connected, with the sync status", async () => {
    app.state = { connected: true, syncing: true };
    serve([], 0);
    render(Transactions);
    expect(await screen.findByText("No transactions yet. The first sync brings in months of history.")).toBeInTheDocument();
    expect(screen.getByText("Syncing…")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Clear filters" })).not.toBeInTheDocument();
  });

  it("says when the filters match nothing, and clears them all", async () => {
    Object.assign(txFilters.transactions, { q: "zzz", account: "a1", category: "Coffee", from: "2026-03-01", to: "2026-03-31", scope: "budget" });
    serve([], 0);
    render(Transactions);
    expect(await screen.findByText("No transactions match these filters.")).toBeInTheDocument();
    expect(screen.queryByText(/No transactions yet/)).not.toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Clear filters" })).toHaveLength(2);
    await userEvent.click(screen.getAllByRole("button", { name: "Clear filters" })[1]);
    expect(txFilters.transactions).toEqual(none());
    await waitFor(() => expect(lastList()).not.toContain("zzz"));
    expect(lastList()).toBe("/api/transactions?ignored=0&limit=100&offset=0");
    expect(location.hash).toBe("#transactions");
    expect(await screen.findByText(/No transactions yet/)).toBeInTheDocument();
    expect(screen.getByRole("searchbox")).toHaveValue("");
    expect(screen.queryByRole("button", { name: "Clear filters" })).not.toBeInTheDocument();
  });

  it("offers Clear filters beside the filters whenever one is on, and reloads the full list", async () => {
    serve();
    render(Transactions);
    await screen.findByText("Alpha");
    expect(screen.queryByRole("button", { name: "Clear filters" })).not.toBeInTheDocument();
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Account" }), "a1");
    await userEvent.click(await screen.findByRole("button", { name: "Clear filters" }));
    expect(txFilters.transactions.account).toBe("");
    await waitFor(() => expect(lastList()).not.toContain("account=a1"));
    expect(screen.getByRole("combobox", { name: "Account" })).toHaveValue("");
  });

  it("shows the error with a way to retry", async () => {
    serve();
    vi.mocked(api).mockImplementation((async (path: string) => {
      if (path.startsWith("/api/transactions?")) throw new Error("Nope");
      if (path === "/api/categories" || path === "/api/recurring") return [];
      if (path === "/api/accounts") return accounts;
      return { events: [] };
    }) as never);
    render(Transactions);
    expect(await screen.findByText("Something went wrong: Nope")).toBeInTheDocument();
  });

  it("saves a category change and marks the row as chosen by you", async () => {
    serve(rows(), 2, (path, o) => (path.endsWith("/category") && o?.method === "POST" ? { also_updated: 0, offer_rule: null } : undefined));
    render(Transactions);
    await screen.findByText("Alpha");
    await pickCategory(screen.getByRole("combobox", { name: /^Category for Alpha(:|$)/ }), "Groceries");
    expect(api).toHaveBeenCalledWith("/api/transactions/a/category", { method: "POST", body: { category: "Groceries" } });
    await waitFor(() => expect(toast).toHaveBeenCalledWith("Coffee → Groceries", expect.objectContaining({ description: "Alpha", action: expect.objectContaining({ label: "Undo" }) })));
  });

  it("under a category filter, changes only a split one's part in it, and loads the list again", async () => {
    txFilters.transactions.category = "Groceries";
    const split = tx({ id: "s", payee: "Market", amount: -100, is_split: 1, splits: [txSplit("Groceries", -60), txSplit("Coffee", -40)],
      match: { amount: -60, categories: ["Groceries"] } });
    serve([split], 1, (path, opts) => (opts?.method === "POST" ? { was: [] } : undefined));
    render(Transactions);
    await screen.findByText("Market");
    const loads = vi.mocked(api).mock.calls.filter((c) => String(c[0]).startsWith("/api/transactions?")).length;
    await pickCategory(screen.getByRole("combobox", { name: /^Category for the Groceries part of Market(:|$)/ }), "Coffee");
    await waitFor(() => expect(api).toHaveBeenCalledWith("/api/transactions/s/category", { method: "POST", body: { category: "Coffee", only: "Groceries" } }));
    await waitFor(() => expect(vi.mocked(api).mock.calls.filter((c) => String(c[0]).startsWith("/api/transactions?")).length).toBeGreaterThan(loads));
    expect(vi.mocked(toast).mock.calls.at(-1)?.[0]).toBe("Groceries → Coffee");
  });

  it("offers to remember the category for the merchant when the server suggests a rule", async () => {
    serve(rows(), 2, (path, o) => (path.endsWith("/category") && o?.method === "POST" ? { also_updated: 0, offer_rule: { merchant: "Alpha" } } : undefined));
    render(Transactions);
    await screen.findByText("Alpha");
    await pickCategory(screen.getByRole("combobox", { name: /^Category for Alpha(:|$)/ }), "Groceries");
    await waitFor(() => expect(toast).toHaveBeenLastCalledWith("Groceries", expect.objectContaining({
      action: expect.objectContaining({ label: "Always for Alpha" }), cancel: expect.objectContaining({ label: "Undo" }) })));
  });

  it("reloads the list when the server also updated other transactions", async () => {
    serve(rows(), 2, (path, o) => (path.endsWith("/category") && o?.method === "POST" ? { also_updated: 4, offer_rule: null } : undefined));
    render(Transactions);
    await screen.findByText("Alpha");
    const lists = () => vi.mocked(api).mock.calls.filter((c) => String(c[0]).startsWith("/api/transactions?") && !String(c[0]).includes("ignored=only") &&
      !String(c[0]).startsWith("/api/transactions?limit=1&")).length;   // (not the Uncategorized pill's count)
    const before = lists();
    await pickCategory(screen.getByRole("combobox", { name: /^Category for Alpha(:|$)/ }), "Groceries");
    await waitFor(() => expect(lists()).toBe(before + 1));
  });

  it("shows the error when saving a category fails", async () => {
    serve(rows(), 2, (path, o) => { if (path.endsWith("/category") && o?.method === "POST") throw new Error("Cannot save"); return undefined; });
    render(Transactions);
    await screen.findByText("Alpha");
    await pickCategory(screen.getByRole("combobox", { name: /^Category for Alpha(:|$)/ }), "Groceries");
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Cannot save"));
  });

  describe("the pills", () => {
    const pills = () => within(screen.getByRole("group", { name: "Show" }));

    it("Uncategorized is the category filter's Uncategorized, in the address too; All takes it off", async () => {
      serve();
      render(Transactions);
      await screen.findByText("Alpha");
      await userEvent.click(pills().getByRole("button", { name: /^Uncategorized/ }));
      await waitFor(() => expect(lastList()).toContain("category=__none__"));
      expect(location.hash).toBe("#transactions?category=__none__");
      expect(pills().getByRole("button", { name: /^Uncategorized/ })).toHaveAttribute("aria-pressed", "true");
      expect(screen.getByRole("combobox", { name: "Category" })).toHaveValue("__none__");
      await userEvent.click(pills().getByRole("button", { name: "All" }));
      await waitFor(() => expect(lastList()).not.toContain("category="));
      expect(location.hash).toBe("#transactions");
    });

    it("Has receipt keeps the search, account and dates, and takes the place of Uncategorized", async () => {
      route.query = "q=al&account=a1&from=2026-01-01&category=__none__";
      serve();
      render(Transactions);
      await screen.findByText("Alpha");
      await userEvent.click(pills().getByRole("button", { name: "Has receipt" }));
      await waitFor(() => expect(lastList()).toContain("q=al&account=a1&from=2026-01-01&receipt=1"));
      expect(lastList()).not.toContain("category=");
      expect(location.hash).toBe("#transactions?q=al&account=a1&from=2026-01-01&receipt=1");
      expect(pills().getByRole("button", { name: "Has receipt" })).toHaveAttribute("aria-pressed", "true");
      expect(pills().getByRole("button", { name: /^Uncategorized/ })).toHaveAttribute("aria-pressed", "false");
    });

    it("opens with Has receipt from the address, and leaves out the scheduled items, which have no receipts", async () => {
      route.query = "receipt=1";
      serve(rows(), 2, (path) => (path.startsWith("/api/overview") ? { events: [{ date: "2099-03-10", name: "Rent", amount: -900, kind: "recurring", key: "r",
        balance_after: 100, account_id: "a1", account: "Checking" }] } : undefined));
      render(Transactions);
      await screen.findByText("Alpha");
      expect(lastList()).toContain("receipt=1");
      expect(pills().getByRole("button", { name: "Has receipt" })).toHaveAttribute("aria-pressed", "true");
      await userEvent.click(await screen.findByRole("tab", { name: "Scheduled" }));
      expect(await screen.findByTestId("nothing-scheduled")).toBeInTheDocument();
    });

    it("To review opens the review list with the same search, account and dates (not Has receipt)", async () => {
      route.query = "q=al&account=a1&receipt=1";
      serve();
      render(Transactions);
      await screen.findByText("Alpha");
      await userEvent.click(pills().getByRole("button", { name: "To review · 3" }));
      expect(location.hash).toBe("#transactions/review");
      expect(txFilters.review).toEqual({ ...none(), q: "al", account: "a1" });
    });

    it("the Uncategorized count goes without its number when it can't be counted", async () => {
      serve(rows(), 2, (path) => { if (path.startsWith("/api/transactions?limit=1&offset=0&category=__none__")) throw new Error("offline"); return undefined; });
      render(Transactions);
      await screen.findByText("Alpha");
      await waitFor(() => expect(vi.mocked(api)).toHaveBeenCalledWith("/api/transactions?limit=1&offset=0&category=__none__&ignored=0"));
      expect(pills().getByRole("button", { name: "Uncategorized" })).toBeInTheDocument();
    });
  });

  describe("filters in the address", () => {
    it("opens with the filters the address has", async () => {
      route.query = "q=rent&from=2026-01-01&to=2026-01-31&min=50&kind=out";
      serve();
      render(Transactions);
      await screen.findByText("Alpha");
      expect(lastList()).toContain("q=rent&from=2026-01-01&to=2026-01-31&min=50&kind=out");
      expect(screen.getByRole("searchbox")).toHaveValue("rent");
      expect(screen.getByRole("button", { name: "Dates: January 2026" })).toBeInTheDocument();
      expect(screen.getByText("Money out")).toBeInTheDocument();
      expect(screen.getByText("$50 or more")).toBeInTheDocument();
    });

    it("writes the filters it has into a plain address (the sidebar's)", async () => {
      txFilters.transactions.category = "Coffee";
      serve();
      render(Transactions);
      await screen.findByText("Alpha");
      expect(location.hash).toBe("#transactions?category=Coffee");
    });

    it("loads other filters when the address changes (Back, Forward)", async () => {
      serve();
      render(Transactions);
      await screen.findByText("Alpha");
      route.query = "account=a1";
      await waitFor(() => expect(lastList()).toContain("account=a1"));
      expect(screen.getByRole("combobox", { name: "Account" })).toHaveValue("a1");
    });

    it("leaves Review's filters out of the address", async () => {
      txFilters.review.q = "zzz";
      serve();
      render(Transactions, { page: "review" });
      await screen.findByText("Alpha");
      expect(location.hash).toBe("#transactions");
    });
  });

  it("filters by a date range from the presets", async () => {
    serve();
    render(Transactions);
    await screen.findByText("Alpha");
    await userEvent.click(screen.getByRole("button", { name: "Dates: All dates" }));
    await userEvent.click(await screen.findByText("This year"));
    const y = new Date().getFullYear();
    await waitFor(() => expect(lastList()).toContain(`from=${y}-01-01&to=${y}-12-31`));
    expect(screen.getByRole("button", { name: "Dates: This year" })).toBeInTheDocument();
  });

  it("filters by kind and amount from More, each a chip you can remove", async () => {
    serve();
    render(Transactions);
    await screen.findByText("Alpha");
    await userEvent.click(screen.getByRole("button", { name: "More filters" }));
    await userEvent.click(await screen.findByText("Transfers"));
    await waitFor(() => expect(lastList()).toContain("kind=transfer"));
    await userEvent.type(screen.getByLabelText("Smallest amount"), "20{Enter}");
    await waitFor(() => expect(lastList()).toContain("min=20"));
    expect(screen.getByRole("button", { name: "More filters (2 on)" })).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    await userEvent.click(screen.getByRole("button", { name: "Any amount" }));
    await waitFor(() => expect(lastList()).not.toContain("min="));
    expect(lastList()).toContain("kind=transfer");
  });

  it("says so on the Scheduled tab too when a filter's reload fails, so the projected items don't look current", async () => {
    let fail = false;
    serve(rows(), 2, (path) => {
      if (path.startsWith("/api/transactions?") && !path.includes("ignored=only") && fail) throw new Error("offline");
      return path.startsWith("/api/overview") ? { events: [{ date: "2026-03-20", name: "Rent", amount: -1500, kind: "recurring", key: "k", balance_after: 1, account_id: "a1", account: "Checking" }] } : undefined;
    });
    render(Transactions);
    await screen.findByText("Alpha");
    await userEvent.click(await screen.findByRole("tab", { name: "Scheduled" }));
    await screen.findByText("Rent");
    fail = true;
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Category" }), "Groceries");
    expect(await screen.findByText("Couldn’t refresh")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });

  it("says so on the Scheduled tab when the first load of the list fails, with a way to try again", async () => {
    let fail = true;
    serve(rows(), 2, (path) => {
      if (path.startsWith("/api/transactions?") && !path.includes("review=1") && fail) throw new Error("offline");
      return path.startsWith("/api/overview") ? { events: [{ date: "2026-03-20", name: "Rent", amount: -1500, kind: "recurring", key: "k", balance_after: 1, account_id: "a1", account: "Checking" }] } : undefined;
    });
    render(Transactions);
    await userEvent.click(await screen.findByRole("tab", { name: "Scheduled" }));
    expect(await screen.findByText(/Something went wrong: offline/)).toBeInTheDocument();
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.queryByText(/Something went wrong/)).not.toBeInTheDocument());
  });

  it("keeps the list and says so when loading it again fails", async () => {
    let fail = false;
    serve(rows(), 2, (path, o) => {
      if (path.startsWith("/api/transactions?") && !path.includes("ignored=only") && fail) throw new Error("offline");
      if (path.endsWith("/category") && o?.method === "POST") { fail = true; return { also_updated: 2, offer_rule: null, was: [] }; }
      return undefined;
    });
    render(Transactions);
    await screen.findByText("Alpha");
    await pickCategory(screen.getByRole("combobox", { name: /^Category for Alpha(:|$)/ }), "Groceries");
    expect(await screen.findByText("Couldn’t refresh")).toBeInTheDocument();
    expect(screen.getByText("Alpha")).toBeInTheDocument();
    expect(summary()).toHaveClass("opacity-50");
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(screen.queryByText("Couldn’t refresh")).not.toBeInTheDocument());
    expect(summary()).not.toHaveClass("opacity-50");
  });

  it("offers to try again when the page's setup fails", async () => {
    let fail = true;
    serve(rows(), 2, (path) => { if (path === "/api/accounts" && fail) throw new Error("offline"); return undefined; });
    render(Transactions);
    expect(await screen.findByText("Something went wrong: offline")).toBeInTheDocument();
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Alpha")).toBeInTheDocument();
  });

  it("opens a transaction's details at their own address, beside the list, from its row (the name, stretched over it)", async () => {
    serve();
    render(Transactions);
    await screen.findByText("Alpha");
    await userEvent.click(screen.getByRole("button", { name: "Alpha" }));
    await waitFor(() => expect(location.hash).toBe("#transactions/a"));
    const panel = await screen.findByRole("region", { name: "Transaction" });
    expect(within(panel).getByRole("heading", { name: "Alpha" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Bravo" })).toBeVisible();   // the list stays in view
    expect(screen.getByRole("button", { name: "Alpha" })).toHaveAttribute("aria-current", "true");
    await waitFor(() => expect(panel).toHaveFocus());
    // Another row's details take their place (no new step for Back).
    await userEvent.click(screen.getByRole("button", { name: "Bravo" }));
    await waitFor(() => expect(location.hash).toBe("#transactions/b"));
    expect(await within(screen.getByRole("region", { name: "Transaction" })).findByRole("heading", { name: "Bravo" })).toBeInTheDocument();
    // Escape closes the panel and gives the keyboard back to the row.
    screen.getByRole("region", { name: "Transaction" }).focus();
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("region", { name: "Transaction" })).not.toBeInTheDocument());
    expect(location.hash).toBe("#transactions");
    await waitFor(() => expect(screen.getByRole("button", { name: "Bravo" })).toHaveFocus());
  });

  it("keeps a search made while the details were open beside the list when they close", async () => {
    serve();
    render(Transactions);
    await screen.findByText("Alpha");
    await userEvent.click(screen.getByRole("button", { name: "Alpha" }));
    await waitFor(() => expect(location.hash).toBe("#transactions/a"));
    await screen.findByRole("region", { name: "Transaction" });
    const search = screen.getByRole("searchbox", { name: "Search transactions" });
    await userEvent.type(search, "blue");
    await waitFor(() => expect(location.hash).toBe("#transactions/a?q=blue"));
    screen.getByRole("region", { name: "Transaction" }).focus();
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("region", { name: "Transaction" })).not.toBeInTheDocument());
    expect(location.hash).toBe("#transactions?q=blue");
    expect(screen.getByRole("searchbox", { name: "Search transactions" })).toHaveValue("blue");
    expect(txFilters.transactions.q).toBe("blue");
  });

  it("opens the details a link names, loading the transaction when the list doesn't have it, and says so when it's gone", async () => {
    const other = tx({ id: "z|9", payee: "Zulu", category: "Coffee" });
    serve(rows(), 2, (path) => (path === "/api/transactions?limit=1&offset=0&id=z%7C9" ? { items: [other], total: 1, sum: 0 }
      : path === "/api/transactions?limit=1&offset=0&id=gone" ? { items: [], total: 0, sum: 0 } : undefined));
    history.replaceState(null, "", "/#transactions/z%7C9"); route.sub = "z%7C9";
    render(Transactions);
    const panel = await screen.findByRole("region", { name: "Transaction" });
    expect(await within(panel).findByRole("heading", { name: "Zulu" })).toBeInTheDocument();
    location.hash = "#transactions/gone";
    expect(await screen.findByText("This transaction isn’t here any more.")).toBeInTheDocument();
  });

  it("reads the open transaction again after a change made in its details, when the list doesn't hold it", async () => {
    let name = "Zulu";
    const copy = () => tx({ id: "z|9", payee: name, category: "Coffee" });
    serve(rows(), 2, (path) => (path === "/api/transactions?limit=1&offset=0&id=z%7C9" ? { items: [copy()], total: 1, sum: 0 } : undefined));
    history.replaceState(null, "", "/#transactions/z%7C9"); route.sub = "z%7C9";
    render(Transactions);
    const panel = await screen.findByRole("region", { name: "Transaction" });
    expect(await within(panel).findByRole("heading", { name: "Zulu" })).toBeInTheDocument();
    name = "Zulu Co";   // what the server holds once the change is saved
    const field = within(panel).getByDisplayValue("Zulu");
    await userEvent.clear(field);
    await userEvent.type(field, "Zulu Co{Enter}");
    expect(await within(panel).findByRole("heading", { name: "Zulu Co" })).toBeInTheDocument();
  });

  it("says the open transaction may be out of date when it can't be read again after a change, holds back the split editor, and recovers on Try again", async () => {
    let name = "Zulu";
    let down = false;
    const copy = () => tx({ id: "z|9", payee: name, category: "Coffee" });
    serve(rows(), 2, (path) => {
      if (path !== "/api/transactions?limit=1&offset=0&id=z%7C9") return undefined;
      return down ? Promise.reject(new Error("offline")) : { items: [copy()], total: 1, sum: 0 };
    });
    history.replaceState(null, "", "/#transactions/z%7C9"); route.sub = "z%7C9";
    render(Transactions);
    const panel = await screen.findByRole("region", { name: "Transaction" });
    expect(await within(panel).findByRole("heading", { name: "Zulu" })).toBeInTheDocument();
    down = true; name = "Zulu Co";
    const field = within(panel).getByDisplayValue("Zulu");
    await userEvent.clear(field);
    await userEvent.type(field, "Zulu Co{Enter}");
    expect(await within(panel).findByText(/may be out of date: offline/)).toBeInTheDocument();
    expect(within(panel).getByRole("button", { name: "Split" })).toBeDisabled();
    down = false;
    await userEvent.click(within(panel).getByRole("button", { name: "Try again" }));
    expect(await within(panel).findByRole("heading", { name: "Zulu Co" })).toBeInTheDocument();
    expect(within(panel).queryByText(/may be out of date/)).not.toBeInTheDocument();
    expect(within(panel).getByRole("button", { name: "Split" })).toBeEnabled();
  });

  it("says the open transaction isn't here any more when a change leaves it deleted, instead of keeping editable details", async () => {
    let gone = false;
    serve(rows(), 2, (path) => (path === "/api/transactions?limit=1&offset=0&id=z%7C9"
      ? { items: gone ? [] : [tx({ id: "z|9", payee: "Zulu", category: "Coffee" })], total: gone ? 0 : 1, sum: 0 } : undefined));
    history.replaceState(null, "", "/#transactions/z%7C9"); route.sub = "z%7C9";
    render(Transactions);
    const panel = await screen.findByRole("region", { name: "Transaction" });
    expect(await within(panel).findByRole("heading", { name: "Zulu" })).toBeInTheDocument();
    gone = true;
    const field = within(panel).getByDisplayValue("Zulu");
    await userEvent.clear(field);
    await userEvent.type(field, "Zulu Co{Enter}");
    expect(await within(panel).findByText("This transaction isn’t here any more.")).toBeInTheDocument();
    expect(within(panel).queryByDisplayValue("Zulu")).not.toBeInTheDocument();
  });

  it("adds a transaction from the button beside the heading", async () => {
    serve();
    render(Transactions);
    await screen.findByText("Alpha");
    await userEvent.click(screen.getByRole("button", { name: "Add" }));
    const dialog = await screen.findByRole("dialog", { name: "Add a transaction" });
    expect(within(dialog).getByRole("combobox", { name: "Account" })).toHaveValue("a1");
  });

  describe("upcoming", () => {
    it("shows projected items that match the filters, on the All tab only", async () => {
      serve(rows(), 2, (path) => (path.startsWith("/api/overview") ? { events: [{ date: "2026-03-20", name: "Rent", amount: -1500, kind: "recurring", key: "k", balance_after: 1, account_id: "a1", account: "Checking" }] } : undefined));
      render(Transactions);
      expect(screen.queryByRole("heading", { name: "Upcoming · projected" })).not.toBeInTheDocument();   // Posted is the first tab
      await allActivity();
      expect(await screen.findByRole("heading", { name: "Upcoming · projected" })).toBeInTheDocument();
      expect(screen.getByText("Rent")).toBeInTheDocument();
    });

    it("takes the old projected items down, with a Retry, when the forecast can't be loaded again", async () => {
      let fail = false;
      const ev = { events: [{ date: "2026-03-20", name: "Rent", amount: -1500, kind: "recurring", key: "k", balance_after: 1, account_id: "a1", account: "Checking" }] };
      serve(rows(), 2, (path) => { if (path.startsWith("/api/overview")) { if (fail) throw new Error("Down"); return ev; } return undefined; });
      render(Transactions);
      await allActivity();
      await userEvent.click(await screen.findByRole("button", { name: "−$1,500.00" }));
      fail = true;
      const input = screen.getByRole("spinbutton", { name: "Amount" });
      await userEvent.clear(input);
      await userEvent.type(input, "1400{Enter}");
      expect(await screen.findByTestId("upcoming-failed")).toHaveTextContent("Couldn’t load what’s coming up.");
      expect(screen.queryByText("Rent")).not.toBeInTheDocument();
      fail = false;
      await userEvent.click(screen.getByRole("button", { name: "Retry" }));
      expect(await screen.findByText("Rent")).toBeInTheDocument();
      expect(screen.queryByTestId("upcoming-failed")).not.toBeInTheDocument();
    });

    it("changes a projected amount and loads the forecast again in place, keeping the list", async () => {
      let amount = -1500;
      serve(rows(), 2, (path, o) => (path.startsWith("/api/overview") ? { events: [{ date: "2026-03-20", name: "Rent", amount, kind: "recurring", key: "k", balance_after: 1, account_id: "a1", account: "Checking" }] }
        : path === "/api/overrides" && o?.method === "POST" ? (amount = -1400, { ok: true }) : undefined));
      const version = app.version;
      render(Transactions);
      await allActivity();
      await userEvent.click(await screen.findByRole("button", { name: "−$1,500.00" }));
      const input = screen.getByRole("spinbutton", { name: "Amount" });
      await userEvent.clear(input);
      await userEvent.type(input, "1400{Enter}");
      expect(await screen.findByRole("button", { name: "−$1,400.00" })).toBeInTheDocument();
      expect(screen.getByText("Alpha")).toBeInTheDocument();
      expect(app.version).toBe(version);
    });

    it("shows a budget's link what's still coming in it, recurring charges on cards included", async () => {
      route.query = "category=Food&from=2026-03-01&to=2026-03-31&scope=budget";
      app.state = { connected: true, review_count: 3, brands: { c1: { institution: "Travel Bank", initial: "T" } } };
      const ev = (date: string, name: string, category: string, extra = {}) =>
        ({ date, name, amount: -20, kind: "recurring", key: `k-${name}`, category, ...extra });
      serve(rows(), 2, (path) => path === "/api/categories" ? [category("Food"), category("Groceries", { parent: "Food" }), category("Coffee")]
        : path.startsWith("/api/overview") ? {
          events: [ev("2026-03-20", "Farm box", "Groceries", { balance_after: 900, account_id: "a1", account: "Checking" }),
            ev("2026-03-21", "Beans", "Coffee", { balance_after: 880, account_id: "a1", account: "Checking" })],
          charges: [ev("2026-03-22", "Meal kit", "Food", { account_id: "c1", account: "Travel Card" }),
            ev("2026-04-22", "Meal kit", "Food", { account_id: "c1", account: "Travel Card" })],
        } : undefined);
      render(Transactions);
      await allActivity();
      const group = (await screen.findByRole("heading", { name: "Upcoming · projected" })).closest("section") ?? document.body;
      await within(group as HTMLElement).findByText("Farm box");
      const kit = within(group as HTMLElement).getByText("Meal kit");
      expect(within(group as HTMLElement).getAllByText("Meal kit")).toHaveLength(1);
      expect(within(group as HTMLElement).queryByText("Beans")).not.toBeInTheDocument();
      expect(kit.closest(".cell")!.querySelector("[data-account-badge]")).toBeNull();   // quiet rows: no bank badge
      expect(kit.closest(".cell")).not.toHaveTextContent("Travel Card");
      expect(within(group as HTMLElement).getAllByText(/projected balance/)).toHaveLength(1);
    });

    it("has three views: Posted (the default) shows only transactions, Scheduled only the projected items, All activity both", async () => {
      serve(rows(), 2, (path) => (path.startsWith("/api/overview") ? { events: [{ date: "2026-03-20", name: "Rent", amount: -1500, kind: "recurring", key: "k", balance_after: 1, account_id: "a1", account: "Checking" }] } : undefined));
      render(Transactions);
      const tab = (name: string) => screen.findByRole("tab", { name });
      expect(await tab("Posted")).toHaveAttribute("aria-selected", "true");
      await screen.findByText("Alpha");
      expect(screen.queryByText("Rent")).not.toBeInTheDocument();
      await userEvent.click(await tab("Scheduled"));
      expect(await screen.findByText("Rent")).toBeInTheDocument();
      expect(screen.queryByText("Alpha")).not.toBeInTheDocument();
      expect(screen.queryByText(/transactions · /)).not.toBeInTheDocument();
      await userEvent.click(await tab("All activity"));
      expect(screen.getByText("Rent")).toBeInTheDocument();
      expect(await screen.findByText("Alpha")).toBeInTheDocument();
      await userEvent.click(await tab("Posted"));
      expect(screen.queryByText("Rent")).not.toBeInTheDocument();
      expect(await screen.findByText("Alpha")).toBeInTheDocument();
    });

    it("says so when nothing is scheduled", async () => {
      serve(rows(), 2, (path) => (path.startsWith("/api/overview") ? { events: [] } : undefined));
      render(Transactions);
      await userEvent.click(await screen.findByRole("tab", { name: "Scheduled" }));
      expect(await screen.findByTestId("nothing-scheduled")).toHaveTextContent("Nothing scheduled");
    });

    it("leaves out projected items from other accounts when filtered to one", async () => {
      txFilters.transactions.account = "a1";
      serve(rows(), 2, (path) => (path.startsWith("/api/overview") ? { events: [{ date: "2026-03-20", name: "Other rent", amount: -5, kind: "recurring", key: "k", balance_after: 1, account_id: "zzz" }] } : undefined));
      render(Transactions);
      await screen.findByText("Alpha");
      await allActivity();
      await screen.findByRole("tab", { name: "All activity", selected: true });
      expect(screen.queryByText("Other rent")).not.toBeInTheDocument();
    });
  });

});


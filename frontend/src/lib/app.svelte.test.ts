// @vitest-environment jsdom
import { toast } from "svelte-sonner";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("./api", () => ({ api: vi.fn(), forgetReplies: vi.fn(), newPage: vi.fn() }));
vi.mock("./categories.svelte", () => ({ loadCategories: vi.fn().mockResolvedValue([]) }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn(), dismiss: vi.fn() }) }));

import { api, newPage } from "./api";
import { loadCategories } from "./categories.svelte";
import { app, boot, checkIn, editing, redirect, refreshState, reload, resolve, route, syncOnVisit, whenBooted } from "./app.svelte";
import { currentPage } from "./nav.svelte";
import type { AppState } from "./types";

const state = (extra: Partial<AppState> = {}): AppState => ({ connected: true, ...extra });
beforeEach(() => {
  vi.mocked(api).mockReset(); vi.mocked(newPage).mockClear();
  app.state = null; app.bootError = ""; app.sessionExpired = false;
});
afterEach(() => { vi.useRealTimers(); document.body.innerHTML = ""; });

describe("routing", () => {
  const go = async (hash: string) => { location.hash = hash; window.dispatchEvent(new HashChangeEvent("hashchange")); };

  it("reads the page and sub-page from the hash", async () => {
    await go("#setup/rules");
    expect(route).toMatchObject({ page: "setup", sub: "rules" });
    await go("#accounts/connections");
    expect(route).toMatchObject({ page: "accounts", sub: "connections" });
  });

  it("treats the old #settings name as the setup page", async () => {
    await go("#settings/rules");
    expect(route).toMatchObject({ page: "setup", sub: "rules" });
  });

  it("opens #investments as a page of its own, and the old Net worth Investments tab (#networth/investments) there too", async () => {
    await go("#investments");
    expect(route).toMatchObject({ page: "investments", sub: "" });
    await go("#networth/investments");
    expect(route).toMatchObject({ page: "investments", sub: "" });
    expect(location.hash).toBe("#investments");
  });

  it("keeps everything after the page as the sub-page, so a holding's page is #investments/holding/<id>", async () => {
    await go("#investments/holding/sec%2F1?period=3M");
    expect(route).toMatchObject({ page: "investments", sub: "holding/sec%2F1", query: "period=3M" });
  });

  it("opens Recurring at #recurring, and the old #budget/recurring there too", async () => {
    await go("#recurring");
    expect(route).toMatchObject({ page: "recurring", sub: "" });
    await go("#budget");
    expect(route).toMatchObject({ page: "budget", sub: "" });
    await go("#budget/recurring?q=rent");
    expect(route).toMatchObject({ page: "recurring", sub: "" });
  });

  // Every old route lands on its new one, with its tab (the sub-path) and query, and lights the right nav item.
  const MOVED: [old: string, address: string, page: string, sub: string, lit: string][] = [
    ["#overview", "#dashboard", "dashboard", "", "dashboard"],
    ["#overview/attention", "#dashboard/attention", "dashboard", "attention", "dashboard"],
    ["#overview?forecast", "#dashboard?forecast", "dashboard", "", "dashboard"],
    ["#networth", "#accounts", "accounts", "", "accounts"],
    ["#networth/equity", "#investments/equity", "investments", "equity", "investments"],
    ["#networth/retirement", "#plan", "plan", "", "plan"],
    ["#reports", "#cashflow", "cashflow", "", "cashflow"],
    ...["cashflow", "breakdown", "merchants", "income", "trends"].map((tab): [string, string, string, string, string] =>
      [`#reports/${tab}`, `#cashflow/${tab}`, "cashflow", tab, "cashflow"]),
    ["#reports/breakdown?month=2026-05", "#cashflow/breakdown?month=2026-05", "cashflow", "breakdown", "cashflow"],
    ["#churning", "#cards", "cards", "", "cards"],
    ...["cards", "benefits", "bank"].map((tab): [string, string, string, string, string] => [`#churning/${tab}`, `#cards/${tab}`, "cards", tab, "cards"]),
    // The old Churning's deeper paths come along: one card, one benefit, one bank bonus, the 5/24 figures, and a query.
    ["#churning/cards/12", "#cards/cards/12", "cards", "cards/12", "cards"],
    ["#churning/benefits/7", "#cards/benefits/7", "cards", "benefits/7", "cards"],
    ["#churning/bank/3", "#cards/bank/3", "cards", "bank/3", "cards"],
    ["#churning/five24", "#cards/five24", "cards", "five24", "cards"],
    ["#churning/cards?person=Alex", "#cards/cards?person=Alex", "cards", "cards", "cards"],
    ["#review", "#transactions/review", "review", "", "transactions"],
    ["#review?q=rent", "#transactions/review?q=rent", "review", "", "transactions"],
    // Settings → Accounts (the bank connections) is Accounts › Connections now; a link to an account keeps its ?account=.
    ["#setup/connections", "#accounts/connections", "accounts", "connections", "accounts"],
    ["#setup/accounts", "#accounts/connections", "accounts", "connections", "accounts"],
    ["#setup/accounts?account=pl%3Aa%7Cb", "#accounts/connections?account=pl%3Aa%7Cb", "accounts", "connections", "accounts"],
    ["#settings/accounts?account=cc", "#accounts/connections?account=cc", "accounts", "connections", "accounts"],
    ["#settings/connections", "#accounts/connections", "accounts", "connections", "accounts"],
  ];
  it.each(MOVED)("redirects %s to %s, with the right nav item lit", async (old, address, page, sub, lit) => {
    await go(old);
    expect(location.hash).toBe(address);
    expect(route).toMatchObject({ page, sub, query: address.split("?")[1] ?? "" });
    expect(currentPage()).toBe(lit);
  });

  it("leaves the new routes and the deep links as they are", async () => {
    for (const hash of ["#dashboard", "#accounts", "#accounts/connections", "#cashflow", "#plan", "#cards", "#transactions/review",
      "#setup/categories", "#setup/services", "#setup/data",
      "#investments/holding/sec1", "#investments/equity", "#transactions?q=rent"]) {
      await go(hash);
      expect(location.hash).toBe(hash);
    }
  });

  it("knows the redirects without the address: none for a current route, #dashboard for none at all", () => {
    expect(redirect("")).toBe("dashboard");
    expect(redirect("networth/retirement/plan")).toBe("plan/plan");
    expect(redirect("setup/rules")).toBe("setup/rules");
    expect(resolve("transactions/review")).toEqual(["review", ""]);
    expect(resolve("transactions/review/a%7C1")).toEqual(["review", "a%7C1"]);   // a transaction's details, from To review
    expect(resolve("transactions/a%7C1")).toEqual(["transactions", "a%7C1"]);
    expect(resolve("settings/rules")).toEqual(["setup", "rules"]);
  });

  it("brings the return from connecting Gmail (/?gmail=…#setup/accounts) to Settings → Services, where Email receipts is", async () => {
    history.replaceState(null, "", "/?gmail=connected#setup/accounts");
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    expect(location.hash).toBe("#setup/services");
    expect(location.search).toBe("?gmail=connected");
    expect(route).toMatchObject({ page: "setup", sub: "services" });
    history.replaceState(null, "", "/");
    expect(redirect("setup/accounts", "?gmail=refused")).toBe("setup/services");
    expect(redirect("setup/accounts", "?other=1")).toBe("accounts/connections");
    expect(redirect("setup/accounts/x")).toBe("setup/accounts/x");
  });

  it("ignores a query string, which belongs to the page's filters", async () => {
    await go("#transactions?q=rent");
    expect(route).toMatchObject({ page: "transactions", sub: "" });
  });

  it("opens the Dashboard when there's no hash, and cancels the old page's reads on every change", async () => {
    await go("#budget");
    vi.mocked(newPage).mockClear();
    await go("");
    expect(route.page).toBe("dashboard");
    expect(newPage).toHaveBeenCalled();
  });
});

describe("editing", () => {
  it("is true while a field has focus, so a redraw doesn't discard what you typed", () => {
    document.body.innerHTML = `<input id="f">`;
    expect(editing()).toBe(false);
    document.getElementById("f")!.focus();
    expect(editing()).toBe(true);
  });

  it("is true while an editor is open", () => {
    document.body.innerHTML = `<div data-editor></div>`;
    expect(editing()).toBe(true);
  });
});

describe("session expiry", () => {
  const signedOut = (background: boolean) =>
    window.dispatchEvent(new CustomEvent("runway:signed-out", { cancelable: true, detail: { background } }));

  it("lets api send you to sign in when nothing's being edited", () => {
    expect(signedOut(false)).toBe(true);
    expect(app.sessionExpired).toBe(false);
  });

  it("keeps you on the page, with the banner, while you're editing or when Runway was only checking in", () => {
    expect(signedOut(true)).toBe(false);
    expect(app.sessionExpired).toBe(true);
    app.sessionExpired = false;
    document.body.innerHTML = `<div data-editor></div>`;
    expect(signedOut(false)).toBe(false);
    expect(app.sessionExpired).toBe(true);
  });

  it("stops watching a sync once signed out", async () => {
    vi.useFakeTimers();
    vi.spyOn(console, "error").mockImplementation(() => {});
    app.state = state({ last_sync_ok: "old" });
    vi.mocked(api).mockImplementation(async (path: string) => {
      if (path === "/api/sync/auto") return { started: true } as never;
      app.sessionExpired = true;
      throw new Error("Your session expired.");
    });
    await syncOnVisit();
    await vi.advanceTimersByTimeAsync(3000);
    expect(api).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(9000);
    expect(api).toHaveBeenCalledTimes(2);
  });
});

describe("state and reload", () => {
  it("refreshState keeps the reply across page changes", async () => {
    vi.mocked(api).mockResolvedValue(state({ version: "1" }));
    await refreshState();
    expect(app.state?.version).toBe("1");
    expect(api).toHaveBeenCalledWith("/api/state", { keep: true });
    await refreshState(true);
    expect(api).toHaveBeenLastCalledWith("/api/state", { keep: true, background: true });
  });

  it("remembers whether the store lookup was on as the page loaded: a page served before it was switched on never offers it", async () => {
    app.lookupServed = null;
    vi.mocked(api).mockResolvedValue(state({ store_lookup: false }));
    await refreshState();
    vi.mocked(api).mockResolvedValue(state({ store_lookup: true }));
    await refreshState(true);
    expect(app.state?.store_lookup).toBe(true);
    expect(app.lookupServed).toBe(false);

    app.lookupServed = null;   // a page served with it on
    await refreshState();
    vi.mocked(api).mockResolvedValue(state({ store_lookup: false }));
    await refreshState(true);
    expect(app.lookupServed).toBe(true);
    expect(app.state?.store_lookup).toBe(false);   // switched off since: Which card? follows the state and stops offering it
  });

  it("reload cancels in-flight reads and bumps the version so the page loads again", () => {
    const v = app.version;
    reload();
    expect(newPage).toHaveBeenCalled();
    expect(app.version).toBe(v + 1);
  });

  it("reload puts you back at your scroll position while the page settles", () => {
    vi.useFakeTimers();
    const scrollTo = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    vi.spyOn(window, "scrollY", "get").mockReturnValueOnce(400).mockReturnValue(0);
    Object.defineProperty(document.documentElement, "scrollHeight", { value: 2000, configurable: true });
    reload();
    vi.advanceTimersByTime(50);
    expect(scrollTo).toHaveBeenCalledWith(0, 400);
    vi.restoreAllMocks();
  });
});

describe("syncOnVisit", () => {
  it("does nothing more when the server says nothing needs syncing", async () => {
    vi.mocked(api).mockResolvedValue({ started: false });
    await syncOnVisit();
    expect(api).toHaveBeenCalledTimes(1);
    expect(api).toHaveBeenCalledWith("/api/sync/auto", { method: "POST", background: true });
  });

  it("survives the server being unreachable", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    vi.mocked(api).mockRejectedValue(new Error("down"));
    await expect(syncOnVisit()).resolves.toBeUndefined();
  });

  it("polls until the sync ends, then says so and loads the page again", async () => {
    vi.useFakeTimers();
    app.state = state({ syncing: false, last_sync_ok: "old" });
    const polls = [state({ syncing: true }), state({ syncing: false, last_sync_ok: "new", last_log: { ok: true, message: "3 new transactions" } })];
    vi.mocked(api).mockImplementation(async (path: string) => (path === "/api/sync/auto" ? { started: true } : polls.shift()) as never);
    await syncOnVisit();
    expect(app.state?.syncing).toBe(true);
    const v = app.version;
    await vi.advanceTimersByTimeAsync(3000);
    expect(app.version).toBe(v);
    await vi.advanceTimersByTimeAsync(3000);
    expect(toast.success).toHaveBeenCalledWith("Synced · 3 new transactions");
    expect(app.version).toBe(v + 1);
  });

  it("doesn't redraw under you when you're typing; it tells you to change page instead", async () => {
    vi.useFakeTimers();
    document.body.innerHTML = `<input id="f">`;
    document.getElementById("f")!.focus();
    app.state = state({ last_sync_ok: "old" });
    vi.mocked(api).mockImplementation(async (path: string) => (path === "/api/sync/auto" ? { started: true }
      : state({ syncing: false, last_sync_ok: "new", last_log: { ok: true, message: "done" } })) as never);
    await syncOnVisit();
    const v = app.version;
    await vi.advanceTimersByTimeAsync(3000);
    expect(toast).toHaveBeenCalledWith("Synced · done. Change page to see the new data.");
    expect(app.version).toBe(v);
  });
});

describe("boot", () => {
  it("shows why when Runway can't be reached, and doesn't start anything", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    vi.mocked(api).mockRejectedValue(new Error("Failed to fetch"));
    await boot();
    expect(app.bootError).toBe("Failed to fetch");
    expect(loadCategories).not.toHaveBeenCalled();
  });

  it("loads state and categories once, and runs whenBooted callbacks", async () => {
    vi.mocked(api).mockImplementation(async (path: string) => (path === "/api/sync/auto" ? { started: false } : state()) as never);
    const early = vi.fn();
    whenBooted(early);
    expect(early).not.toHaveBeenCalled();
    await boot();
    expect(app.bootError).toBe("");
    expect(loadCategories).toHaveBeenCalledOnce();
    expect(early).toHaveBeenCalledOnce();
    const late = vi.fn();
    whenBooted(late);
    expect(late).toHaveBeenCalledOnce();
    await boot();
    expect(loadCategories).toHaveBeenCalledOnce();
  });
});

describe("checking in", () => {
  it("picks up changes every minute without sending you to sign in", async () => {
    vi.mocked(api).mockImplementation(async (path: string) => (path === "/api/sync/auto" ? { started: false } : state()) as never);
    await boot();
    vi.mocked(api).mockClear();
    checkIn();
    expect(api).toHaveBeenCalledWith("/api/state", { keep: true, background: true });
  });

  it("stops, and doesn't sync on coming back to the tab, once signed out", async () => {
    vi.mocked(api).mockImplementation(async (path: string) => (path === "/api/sync/auto" ? { started: false } : state()) as never);
    await boot();
    document.dispatchEvent(new Event("visibilitychange"));
    expect(api).toHaveBeenCalledWith("/api/sync/auto", { method: "POST", background: true });
    vi.mocked(api).mockClear();
    app.sessionExpired = true;
    document.dispatchEvent(new Event("visibilitychange"));
    checkIn();
    expect(api).not.toHaveBeenCalled();
  });
});

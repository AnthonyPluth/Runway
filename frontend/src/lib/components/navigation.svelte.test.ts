// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fireEvent, render, screen, within } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", () => ({ api: vi.fn(), newPage: vi.fn(), session: {} }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { error: vi.fn() }) }));

import { api } from "$lib/api";
import { app, route } from "$lib/app.svelte";
import type { AppState } from "$lib/types";
import MobileNav from "./MobileNav.svelte";
import { resetAttention } from "./shell/shell.svelte";
import Sidebar from "./Sidebar.svelte";

// The sync line reads a time for a sync from today and a date for one from yesterday, so a test of either pins "now" (only Date, so timers
// and userEvent run as usual). The Vitest time zone is America/New_York (vite.config.ts): 17:00Z is midday there, 05:30Z is 00:30.
const pinClock = (iso: string) => { vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date(iso)); };
const MIDDAY = "2026-12-19T17:00:00Z";
afterEach(() => { vi.useRealTimers(); });
const state = (extra: Partial<AppState> = {}): AppState => ({ connected: true, last_sync_ok: new Date(Date.now() - 36e5).toISOString(), ...extra });
// A tap on the dimmed page behind a sheet. Bits UI judges "outside" by where the pointer is, which jsdom has no layout for.
const clickBackdrop = async () => {
  const overlay = document.querySelector<HTMLElement>("[data-slot=sheet-overlay]")!;
  await fireEvent.pointerDown(overlay, { clientX: 5, clientY: 5, button: 0 });
  await fireEvent.pointerUp(overlay, { clientX: 5, clientY: 5, button: 0 });
  await fireEvent.click(overlay);
};
// Opening the More sheet reloads the state; here that gives back what the test set.
// What needs attention (asked for as More opens) never arrives here: shell.svelte.test.ts covers it.
beforeEach(() => { vi.mocked(api).mockReset(); vi.mocked(api).mockImplementation((path: string) => (path.startsWith("/api/overview") ? new Promise(() => {}) : Promise.resolve(app.state)) as never); resetAttention(); app.state = null; route.page = "dashboard"; route.sub = ""; });

describe("Sidebar", () => {
  it("links to every page and marks the current one", () => {
    app.state = state();
    route.page = "budget";
    render(Sidebar);
    const nav = screen.getByRole("navigation", { name: "Main" });
    for (const [name, href] of [["Dashboard", "#dashboard"], ["Accounts", "#accounts"], ["Transactions", "#transactions"], ["Cash Flow", "#cashflow"],
      ["Budget", "#budget"], ["Recurring", "#recurring"], ["Investments", "#investments"], ["Plan", "#plan"], ["Cards & rewards", "#cards"], ["Settings", "#setup"]])
      expect(within(nav).getByRole("link", { name })).toHaveAttribute("href", href);
    expect(within(nav).getByRole("link", { name: "Budget" })).toHaveAttribute("aria-current", "page");
    expect(within(nav).getByRole("link", { name: "Dashboard" })).not.toHaveAttribute("aria-current");
  });

  it("lists the eight pages in the design's order, then Cards & rewards and Settings under Tools", () => {
    app.state = state();
    render(Sidebar);
    const nav = screen.getByRole("navigation", { name: "Main" });
    expect(Array.from(nav.querySelectorAll("a, p")).map((e) => e.textContent!.trim())).toEqual(
      ["Dashboard", "Accounts", "Transactions", "Cash Flow", "Budget", "Recurring", "Investments", "Plan", "Tools", "Cards & rewards", "Settings"]);
    const label = within(nav).getByText("Tools");
    expect(label).toHaveClass("text-xs", "text-ink-3", "rail:hidden");
  });

  it("lights the current page with the raised surface and a blue icon", () => {
    app.state = state();
    route.page = "cashflow";
    render(Sidebar);
    const link = within(screen.getByRole("navigation", { name: "Main" })).getByRole("link", { name: "Cash Flow" });
    expect(link).toHaveClass("bg-card-2", "text-ink");
    expect(link.querySelector("svg")).toHaveClass("text-link");
  });

  it.each([["investments", "", "Investments"], ["investments", "holding/sec1", "Investments"], ["investments", "equity", "Investments"], ["plan", "", "Plan"],
    ["accounts", "", "Accounts"], ["cashflow", "breakdown", "Cash Flow"], ["cards", "benefits", "Cards & rewards"], ["setup", "connections", "Settings"], ["recurring", "", "Recurring"]])(
    "keeps %s/%s lit as %s", (page, sub, label) => {
      app.state = state();
      route.page = page; route.sub = sub;
      render(Sidebar);
      const nav = screen.getByRole("navigation", { name: "Main" });
      expect(within(nav).getByRole("link", { name: label })).toHaveAttribute("aria-current", "page");
      expect(within(nav).getAllByRole("link").filter((l) => l.hasAttribute("aria-current"))).toHaveLength(1);
    });

  it("shows Review as part of Transactions", () => {
    app.state = state();
    route.page = "review";
    render(Sidebar);
    expect(screen.getByRole("link", { name: /Transactions/ })).toHaveAttribute("aria-current", "page");
  });

  it("badges Transactions with what needs review", () => {
    app.state = state({ review_count: 7 });
    render(Sidebar);
    expect(screen.getByRole("link", { name: /Transactions/ })).toHaveTextContent("7");
  });

  it("shows the sync status at its foot, \"Synced 9:02 AM\" style, and the version on the name", () => {
    pinClock(MIDDAY);
    app.state = state({ version: "1.4.0" });
    render(Sidebar);
    expect(screen.getByRole("link", { name: /Runway/ })).toHaveAttribute("title", "Runway 1.4.0");
    expect(screen.getByRole("status")).toHaveTextContent(/^Synced \d{1,2}:\d{2} [AP]M$/);
    expect(within(screen.getByRole("status")).queryByRole("link")).toBeNull();
  });

  it("shows who's signed in, with initials and a sign-out link, but nothing for the local user", () => {
    app.state = state({ user: { name: "Ann Lee", email: "ann@x.com" } });
    const { unmount } = render(Sidebar);
    expect(screen.getByText("AL")).toBeInTheDocument();
    expect(screen.getByText("Ann Lee")).toHaveAttribute("title", "ann@x.com");
    expect(screen.getByRole("link", { name: "Sign out" })).toBeInTheDocument();
    unmount();
    app.state = state({ user: { local: true } });
    render(Sidebar);
    expect(screen.queryByRole("link", { name: "Sign out" })).not.toBeInTheDocument();
  });

  it("uses the email's parts for initials when there's no name", () => {
    app.state = state({ user: { email: "jo.smith@x.com" } });
    render(Sidebar);
    expect(screen.getByText("JS")).toBeInTheDocument();
  });

  it("tells a failed sync apart", () => {
    app.state = state({ last_log: { ok: false, message: "Bank said no" } });
    render(Sidebar);
    expect(screen.getByRole("status")).toHaveTextContent("Last sync failed");
    expect(screen.getByRole("status")).toHaveAttribute("title", "Bank said no");
    expect(screen.getByText("Bank said no")).toBeInTheDocument();
    expect(within(screen.getByRole("status")).getByRole("link", { name: "Last sync failed" })).toHaveAttribute("href", "#accounts/connections");
  });

  it("warns, in view, when a bank needs attention after a sync that worked", () => {
    app.state = state({ sync_warnings: ["Chase: log in again"] });
    render(Sidebar);
    const link = within(screen.getByRole("status")).getByRole("link", { name: "Synced · 1 bank needs attention" });
    expect(link).toHaveAttribute("href", "#accounts/connections");
    expect(link).toHaveClass("text-warning");
    expect(screen.getByText("Chase: log in again")).toHaveClass("truncate");
  });

  it("shows a date, not a time, for a sync that was yesterday", () => {
    pinClock("2026-12-19T05:30:00Z");
    app.state = state();
    render(Sidebar);
    expect(screen.getByRole("status")).toHaveTextContent(/^Synced Dec 18$/);
  });

  it("says how old a sync from days ago is", () => {
    app.state = state({ last_sync_ok: new Date(Date.now() - 3 * 864e5).toISOString() });
    render(Sidebar);
    expect(within(screen.getByRole("status")).getByRole("link", { name: "Updated 3 days ago" })).toBeInTheDocument();
  });
});

describe("Sidebar as a tablet rail", () => {
  it("is 72px wide from 768 to 1023 and the full 232px sidebar from 1024", () => {
    app.state = state();
    render(Sidebar);
    const aside = screen.getByRole("complementary");
    // The rail: and wide: variants are the tablet and desktop media queries (app.css), so these are the widths at each size.
    expect(aside).toHaveClass("w-[232px]", "rail:w-[72px]", "desktop:flex", "hidden");
    expect(aside.className).not.toMatch(/(^|\s)(md|lg):/);
  });

  it("keeps every destination's accessible name, and shows the label as a tooltip on hover and keyboard focus", () => {
    app.state = state();
    render(Sidebar);
    const nav = screen.getByRole("navigation", { name: "Main" });
    for (const name of ["Dashboard", "Accounts", "Transactions", "Cash Flow", "Budget", "Investments", "Plan", "Cards & rewards"]) {
      const link = within(nav).getByRole("link", { name });
      expect(link).toHaveClass("rail:size-11", "group/nav");
      const tip = within(link).getByText(name);
      expect(tip).toHaveClass("rail:opacity-0", "rail:group-hover/nav:opacity-100", "rail:group-focus-visible/nav:opacity-100");
    }
    expect(screen.getByRole("link", { name: "Settings" })).toHaveClass("rail:size-11");
  });

  it("lights the current destination in the rail, and badges Transactions on the icon", () => {
    app.state = state({ review_count: 7 });
    route.page = "budget";
    render(Sidebar);
    const nav = screen.getByRole("navigation", { name: "Main" });
    expect(within(nav).getByRole("link", { name: "Budget" })).toHaveClass("rail:before:bg-link", "bg-card-2");
    expect(within(nav).getByRole("link", { name: "Dashboard" })).not.toHaveClass("rail:before:bg-link");
    expect(within(nav).getByRole("link", { name: /Transactions/ })).toHaveTextContent("7");
    // A quiet count at the row's end in the sidebar, as the design has it; a badge on the icon in the rail.
    const count = within(nav).getByRole("link", { name: /Transactions/ }).querySelector("span.ml-auto")!;
    expect(count).toHaveClass("text-ink-3", "rail:absolute", "rail:bg-primary");
    expect(count.textContent!.replace(/\s+/g, " ").trim()).toBe("7 to review");
  });

  it("has a Menu button that opens a sheet with the full labels, the account and sync details and sign-out", async () => {
    app.state = state({ version: "1.4.0", user: { name: "Ann Lee", email: "ann@x.com" }, review_count: 3, sync_warnings: ["Chase: log in again"] });
    render(Sidebar);
    const menu = screen.getByRole("button", { name: "Menu, Synced · 1 bank needs attention" });
    expect(screen.getByTestId("sync-dot")).toHaveClass("bg-warning");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await userEvent.click(menu);
    const sheet = screen.getByRole("dialog");
    const pages = within(sheet).getByRole("navigation", { name: "All pages" });
    expect(within(pages).getAllByRole("link").map((l) => l.textContent!.replace(/\s+/g, " ").trim())).toEqual(
      ["Dashboard", "Accounts", "Transactions 3 to review", "Cash Flow", "Budget", "Recurring", "Investments", "Plan", "Cards & rewards", "Settings"]);
    // The sheet keeps the Tools label, which the rail itself hides.
    expect(within(pages).getByText("Tools")).not.toHaveClass("rail:hidden");
    expect(within(sheet).getByRole("link", { name: "Accounts" })).toHaveAttribute("href", "#accounts");
    expect(within(sheet).getByText("Ann Lee")).toBeInTheDocument();
    expect(within(sheet).getByRole("link", { name: "Synced · 1 bank needs attention" })).toHaveAttribute("href", "#accounts/connections");
    expect(within(sheet).getByText("Chase: log in again")).toBeInTheDocument();
    expect(within(sheet).getByRole("link", { name: "Sign out" })).toHaveAttribute("href", "/auth/logout");
  });

  it("traps focus in the menu sheet and gives it back to Menu on Escape", async () => {
    app.state = state();
    render(Sidebar);
    const menu = screen.getByRole("button", { name: "Menu" });
    await userEvent.click(menu);
    const sheet = screen.getByRole("dialog");
    await userEvent.tab();
    await userEvent.tab();
    expect(sheet).toContainElement(document.activeElement as HTMLElement);
    for (let i = 0; i < 20; i++) await userEvent.tab();
    expect(sheet).toContainElement(document.activeElement as HTMLElement);
    await userEvent.keyboard("{Escape}");
    await vi.waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(menu).toHaveFocus();
  });

  it("slides the menu in from the left, where the rail is", async () => {
    app.state = state();
    render(Sidebar);
    await userEvent.click(screen.getByRole("button", { name: "Menu" }));
    const sheet = screen.getByRole("dialog");
    expect(sheet).toHaveClass("md:left-0", "md:data-[state=open]:slide-in-from-left", "md:data-[state=closed]:slide-out-to-left");
    expect(sheet).not.toHaveClass("md:data-[state=open]:slide-in-from-right", "md:right-0");
  });

  it("closes the menu when you follow the sync warning, even from Settings", async () => {
    app.state = state({ sync_warnings: ["Chase: log in again"] });
    route.page = "setup"; route.sub = "";
    render(Sidebar);
    await userEvent.click(screen.getByRole("button", { name: /^Menu/ }));
    const link = within(screen.getByRole("dialog")).getByRole("link", { name: "Synced · 1 bank needs attention" });
    link.addEventListener("click", (e) => e.preventDefault());   // (no hash change left over for the next test)
    await userEvent.click(link);
    await vi.waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("closes the menu when only the part after the slash changes", async () => {
    app.state = state();
    route.page = "setup"; route.sub = "";
    render(Sidebar);
    await userEvent.click(screen.getByRole("button", { name: "Menu" }));
    route.sub = "connections";
    await vi.waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("closes the menu when you go to a page", async () => {
    app.state = state();
    render(Sidebar);
    await userEvent.click(screen.getByRole("button", { name: "Menu" }));
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("link", { name: "Cash Flow" }));
    await vi.waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });
});

describe("MobileNav", () => {
  it("has the four tabs, Dashboard, Accounts, Transactions and Cash Flow, and a More button for the rest", () => {
    app.state = state();
    render(MobileNav);
    const bar = screen.getByRole("navigation", { name: "Main" });
    expect(within(bar).getAllByRole("link").map((l) => l.textContent!.trim())).toEqual(["Dashboard", "Accounts", "Transactions", "Cash Flow"]);
    expect(within(bar).getAllByRole("link").map((l) => l.getAttribute("href"))).toEqual(["#dashboard", "#accounts", "#transactions", "#cashflow"]);
    expect(within(bar).getByRole("button", { name: "More" })).toHaveAttribute("aria-expanded", "false");
  });

  it.each([["dashboard", "", "Dashboard"], ["dashboard", "attention", "Dashboard"], ["accounts", "", "Accounts"], ["transactions", "", "Transactions"],
    ["review", "", "Transactions"], ["cashflow", "merchants", "Cash Flow"]])("lights its tab on %s/%s", (page, sub, label) => {
    app.state = state();
    route.page = page; route.sub = sub;
    render(MobileNav);
    const lit = within(screen.getByRole("navigation", { name: "Main" })).getAllByRole("link").filter((l) => l.hasAttribute("aria-current"));
    expect(lit.map((l) => l.textContent!.trim())).toEqual([label]);
    expect(screen.getByRole("button", { name: "More" })).toHaveClass("text-ink-3");
  });

  it("is docked to the bottom edge over 96% of the background, a hairline along its top, with 48px tabs", () => {
    app.state = state();
    render(MobileNav);
    const bar = screen.getByRole("navigation", { name: "Main" });
    expect(bar).toHaveClass("fixed", "inset-x-0", "bottom-0", "border-t", "border-border", "bg-background/96", "pb-[max(6px,env(safe-area-inset-bottom))]");
    expect(bar.firstElementChild).toHaveClass("grid", "grid-cols-5");
    for (const tab of within(bar).getAllByRole("link")) expect(tab).toHaveClass("min-h-12");
  });

  it("draws the inactive tabs in ink-3, and the current one white with its icon on a blue tint", () => {
    app.state = state();
    render(MobileNav);
    const bar = screen.getByRole("navigation", { name: "Main" });
    expect(within(bar).getByRole("link", { name: "Transactions" })).toHaveClass("text-ink-3");
    expect(within(bar).getByRole("button", { name: /More/ })).toHaveClass("text-ink-3");
    const here = within(bar).getByRole("link", { name: "Dashboard" });
    expect(here).toHaveClass("text-ink");
    expect(here.querySelector("svg")!.parentElement).toHaveClass("bg-link/16", "text-link");
  });

  it("starts the page below the status bar with a small gap, and adds nothing where there is no inset", () => {
    const css = readFileSync(resolve(__dirname, "../../app.css"), "utf8");
    // 1rem under the inset, plus min(inset, 0.5rem): 1rem with no inset, 1.5rem under an iPhone's.
    expect(css).toMatch(/--page-top:\s*calc\(env\(safe-area-inset-top\) \+ 1rem \+ min\(env\(safe-area-inset-top\), 0\.5rem\)\)/);
    const shell = readFileSync(resolve(__dirname, "../../App.svelte"), "utf8");
    expect(shell).toContain("pt-[var(--page-top)]");
  });

  it("is the height app.css calls --tabbar-h, which the page padding and the toasts are measured from", () => {
    const css = readFileSync(resolve(__dirname, "../../app.css"), "utf8");
    // 1px edge + 6px + 48px of tabs + the inset, at least 6px: 61px with no inset, 89px with an iPhone's 34px.
    expect(css).toMatch(/--tabbar-h:\s*calc\(55px \+ max\(6px, env\(safe-area-inset-bottom\)\)\)/);
    const shell = readFileSync(resolve(__dirname, "../../App.svelte"), "utf8");
    expect(shell).toContain("pb-[calc(var(--tabbar-h)+2rem)]");
  });

  it("dots More when the sync needs attention, so it's seen without opening the sheet", async () => {
    app.state = state();
    const { unmount } = render(MobileNav);
    expect(screen.queryByTestId("sync-dot")).toBeNull();
    unmount();
    app.state = state({ sync_warnings: ["Chase: log in again"] });
    render(MobileNav);
    expect(screen.getByTestId("sync-dot")).toHaveClass("bg-warning");
    const more = screen.getByRole("button", { name: "More, Synced · 1 bank needs attention" });
    await userEvent.click(more);
    const sheet = screen.getByRole("dialog", { name: "More" });
    expect(within(sheet).getByRole("link", { name: "Synced · 1 bank needs attention" })).toHaveAttribute("href", "#accounts/connections");
    expect(within(sheet).getByText("Chase: log in again")).toBeInTheDocument();
  });

  it("dots More in red when the last sync failed", () => {
    app.state = state({ last_log: { ok: false, message: "Down" } });
    render(MobileNav);
    expect(screen.getByTestId("sync-dot")).toHaveClass("bg-destructive");
  });

  it("has no review badge on Transactions, as the design has it (the count is on the Dashboard and the sidebar)", () => {
    app.state = state({ review_count: 120 });
    render(MobileNav);
    expect(within(screen.getByRole("navigation", { name: "Main" })).getByRole("link", { name: "Transactions" })).toHaveTextContent(/^Transactions$/);
  });

  it("opens a sheet of the other pages, and closes it on Escape", async () => {
    app.state = state({ version: "1.4.0", user: { name: "Ann", email: "ann@x.com" } });
    render(MobileNav);
    await userEvent.click(screen.getByRole("button", { name: "More" }));
    const sheet = screen.getByRole("dialog", { name: "More" });
    for (const name of [/^Budget/, /^Investments/, /^Plan/, /^Cards & rewards/, /^Settings/]) expect(within(sheet).getByRole("link", { name })).toBeInTheDocument();
    expect(within(sheet).queryByRole("link", { name: /^Accounts/ })).not.toBeInTheDocument();
    expect(within(sheet).getByRole("link", { name: "Recurring" })).toHaveAttribute("href", "#recurring");
    expect(sheet).toHaveTextContent("Runway 1.4.0");
    expect(within(sheet).getByRole("link", { name: /Sign out ann@x\.com/ })).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    // The sheet unmounts once its exit transition ends (a frame later since bits-ui 2.20), so wait for it.
    await vi.waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("closes the sheet when you go to a page", async () => {
    app.state = state();
    render(MobileNav);
    await userEvent.click(screen.getByRole("button", { name: "More" }));
    route.page = "budget";
    await vi.waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it.each([["budget", ""], ["recurring", ""], ["investments", "holding/sec1"], ["investments", "equity"], ["plan", ""], ["cards", "benefits"], ["setup", "rules"]])(
    "lights up More on %s/%s, which lives in the sheet, with no tab lit", (page, sub) => {
      app.state = state();
      route.page = page; route.sub = sub;
      render(MobileNav);
      expect(screen.getByRole("button", { name: "More" })).toHaveClass("text-ink");
      expect(within(screen.getByRole("navigation", { name: "Main" })).getAllByRole("link").some((l) => l.hasAttribute("aria-current"))).toBe(false);
    });

  describe("More sheet list", () => {
    const open = async (extra: Partial<AppState> = {}) => {
      app.state = state(extra);
      render(MobileNav);
      await userEvent.click(screen.getByRole("button", { name: /^More/ }));
      return screen.getByRole("dialog", { name: "More" });
    };

    it("is titled More, with the six pages as one list in order under Needs attention, each with its line and a hidden chevron", async () => {
      const sheet = await open();
      expect(within(sheet).getByRole("heading", { name: "More" })).toHaveClass("text-[17px]", "font-semibold");
      const nav = within(sheet).getByRole("navigation", { name: "More pages" });
      const links = within(nav).getAllByRole("link");
      expect(links.map((a) => Array.from(a.querySelectorAll("span > span")).map((x) => x.textContent!.trim()))).toEqual([["Budget"], ["Recurring"],
        ["Investments"], ["Plan", "Retirement, goals"], ["Cards & rewards", "Churning, best card, tasks"], ["Settings", "Categories, rules, receipts, notifications, data"]]);
      expect(links.map((a) => a.getAttribute("href"))).toEqual(["#budget", "#recurring", "#investments", "#plan", "#cards", "#setup"]);
      for (const a of links) {
        expect(a).toHaveClass("min-h-[60px]", "border-t", "border-border");
        expect(a.querySelector("svg.lucide-chevron-right")).toHaveAttribute("aria-hidden", "true");
      }
    });

    it("marks the current page with a medium label and a blue icon, and no box", async () => {
      route.page = "plan";
      const sheet = await open();
      const here = within(sheet).getByRole("link", { name: /^Plan/ });
      expect(here).toHaveAttribute("aria-current", "page");
      expect(here).not.toHaveClass("bg-muted", "border");
      expect(within(here).getByText("Plan")).toHaveClass("font-medium");
      expect(here.querySelector("svg")!.parentElement).toHaveClass("text-link");
      const other = within(sheet).getByRole("link", { name: /^Budget/ });
      expect(within(other).getByText("Budget")).not.toHaveClass("font-medium");
      expect(other.querySelector("svg")!.parentElement).toHaveClass("text-ink-2");
    });

    it("says how many recurring items are overdue on Recurring's row, and nothing when none are", async () => {
      const sheet = await open({ recurring_missed: 7 });
      expect(within(within(sheet).getByRole("link", { name: /Recurring/ })).getByText("7 overdue")).toHaveClass("text-warning");
      expect(within(sheet).getAllByText(/overdue/)).toHaveLength(1);
      await userEvent.keyboard("{Escape}");
      await vi.waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
      app.state = state({ recurring_missed: 0 });
      await userEvent.click(screen.getByRole("button", { name: "More" }));
      expect(screen.queryByText(/overdue/)).toBeNull();
    });

    it("loads the state again each time it opens, so the count follows what you did on Recurring", async () => {
      await open({ recurring_missed: 3 });
      expect(api).toHaveBeenCalledWith("/api/state", expect.anything());
      vi.mocked(api).mockImplementation((path: string) => (path.startsWith("/api/overview") ? new Promise(() => {}) : Promise.resolve(state({ recurring_missed: 2 }))) as never);
      await userEvent.keyboard("{Escape}");
      await vi.waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
      await userEvent.click(screen.getByRole("button", { name: "More" }));
      expect(await screen.findByText("2 overdue")).toBeInTheDocument();
    });

    it("keeps the two columns for a phone on its side and one column upright", async () => {
      const nav = within(await open()).getByRole("navigation", { name: "More pages" });
      expect(nav).toHaveClass("landscape:grid", "landscape:grid-cols-2");
      expect(nav).not.toHaveClass("grid");
    });

    it("ends with Sign out at the left and the version at the right, and no line when there is neither", async () => {
      const sheet = await open({ version: "1.4.0", user: { name: "Ann", email: "ann@x.com" } });
      const out = within(sheet).getByRole("link", { name: "Sign out ann@x.com" });
      expect(out.parentElement).toHaveTextContent("Sign out ann@x.com Runway 1.4.0");
      expect(out.querySelector("svg")).toBeNull();
      expect(out.parentElement).toHaveClass("min-h-11", "justify-between", "text-[13px]", "text-ink-3");
      await userEvent.keyboard("{Escape}");
      await vi.waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    });

    it("has no last line without a user or a version", async () => {
      const sheet = await open({ user: { local: true } });
      expect(within(sheet).queryByRole("link", { name: /Sign out/ })).toBeNull();
      expect(sheet).not.toHaveTextContent("Runway ");
    });

    it("ends with the sync line, \"Synced 9:02 AM · Sync now\"", async () => {
      pinClock(MIDDAY);
      const sheet = await open();
      const status = within(sheet).getByRole("status");
      expect(status).toHaveTextContent(/^Synced \d{1,2}:\d{2} [AP]M · Sync now$/);
      expect(within(status).getByRole("button", { name: "Sync now" })).toHaveClass("text-link");
    });

    it("links a sync problem to the connections, with the bank's message under it", async () => {
      const sheet = await open({ sync_warnings: ["Chase: log in again"] });
      const status = within(sheet).getByRole("status");
      expect(within(status).getByRole("link", { name: /Synced/ })).toHaveClass("min-h-11", "underline", "text-warning");
      expect(within(sheet).getByText("Chase: log in again")).toHaveClass("text-[13px]", "text-ink-3");
      expect(within(sheet).getByRole("button", { name: "Sync now" })).toHaveTextContent("Sync now");
    });

    it("shows the sync text plainly when nothing is wrong, and no Sync now without a bank", async () => {
      const sheet = await open({ connected: false, last_sync_ok: null });
      expect(within(sheet).queryByRole("button", { name: "Sync now" })).toBeNull();
      expect(within(sheet).getByRole("status")).toHaveTextContent("Bank not connected");
    });
  });

  describe("More sheet focus", () => {
    // jsdom has no layout, so every element looks hidden to the focus trap's tabbable check; give each a box.
    beforeEach(() => { vi.spyOn(Element.prototype, "getClientRects").mockImplementation(() => [{}] as unknown as DOMRectList); });
    afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); });
    const openMore = async () => {
      app.state = state({ version: "1.4.0", user: { name: "Ann", email: "ann@x.com" } });
      render(MobileNav);
      const more = screen.getByRole("button", { name: "More" });
      await userEvent.click(more);
      return { more, sheet: await screen.findByRole("dialog", { name: "More" }) };
    };
    const tabbables = (sheet: HTMLElement) => Array.from(sheet.querySelectorAll<HTMLElement>("a[href], button:not([disabled])"));

    it("stays a bottom sheet at md widths, where a phone turned sideways is", async () => {
      const { sheet } = await openMore();
      expect(sheet).toHaveClass("md:inset-x-0", "md:h-auto", "md:rounded-t-2xl");
      expect(sheet).not.toHaveClass("md:right-0", "md:w-[440px]", "md:inset-y-0");
    });

    it("moves focus into the sheet when it opens", async () => {
      const { sheet } = await openMore();
      await vi.waitFor(() => expect(sheet).toContainElement(document.activeElement as HTMLElement));
    });

    it("traps Tab going forward, past the last control and round again", async () => {
      const { sheet } = await openMore();
      await vi.waitFor(() => expect(sheet).toContainElement(document.activeElement as HTMLElement));
      const seq: string[] = [];
      for (let i = 0; i < tabbables(sheet).length * 2 + 2; i++) {
        seq.push((document.activeElement?.textContent || document.activeElement?.tagName || "").trim().slice(0, 12));
        await userEvent.tab();
        expect(sheet, `steps ${seq.join(" > ")}`).toContainElement(document.activeElement as HTMLElement);
      }
    });

    it("traps Shift+Tab going backward, past the first control and round again", async () => {
      const { sheet } = await openMore();
      await vi.waitFor(() => expect(sheet).toContainElement(document.activeElement as HTMLElement));
      const seq: string[] = [];
      for (let i = 0; i < tabbables(sheet).length * 2 + 2; i++) {
        seq.push((document.activeElement?.textContent || document.activeElement?.tagName || "").trim().slice(0, 12));
        await userEvent.tab({ shift: true });
        expect(sheet, `steps ${seq.join(" > ")}`).toContainElement(document.activeElement as HTMLElement);
      }
    });

    it("makes the bottom tabs inert while open, and live again after", async () => {
      const { sheet } = await openMore();
      const bar = screen.getByRole("navigation", { name: "Main", hidden: true });
      expect(bar).toHaveAttribute("inert");
      await userEvent.keyboard("{Escape}");
      await vi.waitFor(() => expect(sheet).not.toBeInTheDocument());
      expect(bar).not.toHaveAttribute("inert");
    });

    it("returns focus to More on Escape", async () => {
      const { more } = await openMore();
      await userEvent.keyboard("{Escape}");
      await vi.waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
      await vi.waitFor(() => expect(more).toHaveFocus());
    });

    it("returns focus to More on the Close button", async () => {
      const { more, sheet } = await openMore();
      await userEvent.click(within(sheet).getByRole("button", { name: "Close" }));
      await vi.waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
      await vi.waitFor(() => expect(more).toHaveFocus());
    });

    it("closes from the backdrop and returns focus to More", async () => {
      const { more } = await openMore();
      await clickBackdrop();
      await vi.waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
      await vi.waitFor(() => expect(more).toHaveFocus());
    });

    it("closes on choosing a page without pulling focus back to More", async () => {
      vi.useFakeTimers({ shouldAdvanceTime: true });
      const { more, sheet } = await openMore();
      await vi.waitFor(() => expect(sheet).toContainElement(document.activeElement as HTMLElement));
      route.page = "cashflow";
      await vi.waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
      await vi.advanceTimersByTimeAsync(50);
      expect(more).not.toHaveFocus();
    });

    it("can be opened and closed repeatedly without leaving the page locked", async () => {
      const { more } = await openMore();
      for (let i = 0; i < 3; i++) {
        await userEvent.keyboard("{Escape}");
        await vi.waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
        await vi.waitFor(() => expect(document.body.style.pointerEvents).not.toBe("none"));
        await userEvent.click(more);
        await screen.findByRole("dialog", { name: "More" });
      }
      await userEvent.keyboard("{Escape}");
      await vi.waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
      await vi.waitFor(() => expect(document.body.style.pointerEvents).not.toBe("none"));
      expect(document.querySelectorAll("[data-bits-focus-guard], [data-focus-guard]")).toHaveLength(0);
    });
  });

  it("closes the sheet from the backdrop", async () => {
    app.state = state();
    render(MobileNav);
    await userEvent.click(screen.getByRole("button", { name: "More" }));
    await clickBackdrop();
    await vi.waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });
});

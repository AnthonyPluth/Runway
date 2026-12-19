// @vitest-environment jsdom
import { cleanup, render, screen, within } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from "vitest";

vi.mock("$lib/api", async (orig) => ({ ...(await orig()), api: vi.fn(), newPage: vi.fn() }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));

import { api } from "$lib/api";
import { app, route } from "$lib/app.svelte";
import MobileNav from "$lib/components/MobileNav.svelte";
import type { AppState, Overview } from "$lib/types";
import AttentionButton from "./AttentionButton.svelte";
import PhoneHeader from "./PhoneHeader.svelte";
import ShellSheets from "./ShellSheets.svelte";
import { attention, currentCount, putAway, resetAttention, shell, useForecast } from "./shell.svelte";
import TopBar from "./TopBar.svelte";

const TODAY = "2026-06-17";
const fc = (extra: Partial<Overview> = {}): Overview => ({
  today: TODAY, dates: [TODAY, "2026-06-18"], total: [1000, 900], low: { date: "2026-06-18", balance: 900 },
  accounts: [{ id: "chk", name: "Everyday Checking", kind: "checking", balance: 1000, balance_date: TODAY }],
  events: [], cards: [], unlinked_cards: [], warnings: [], warning_links: [], missed: [], budget: null, ...extra,
} as Overview);
const VISA = "Rewards Visa: choose which account pays it in Accounts › Connections.";
const GYM = { key: "rec:7:2026-06-12", recurring_id: 7, name: "Gym", amount: -40, date: "2026-06-12" };
const TWO = (dismissed: string[] = []) => fc({
  warning_links: [{ text: VISA, href: "#accounts/connections", group: "cards", subject: "Rewards Visa", short: "No paying account · choose one" }],
  missed: [GYM], dismissed_warnings: dismissed,
});
const STATE: AppState = { connected: true, horizon_days: 90, last_sync_ok: new Date().toISOString(),
  setup: { bank: true, primary: true, recurring: true, budgets: true, dismissed: true } };

let reply: () => Overview;
let saved: unknown[];
beforeEach(() => {
  reply = () => TWO();
  saved = [];
  vi.mocked(api).mockReset();
  vi.mocked(api).mockImplementation(async (path: string, opts?: { method?: string; body?: unknown }) => {
    if (opts?.method) { saved.push(opts.body); return { ok: true } as never; }
    if (path.startsWith("/api/overview")) return reply() as never;
    if (path === "/api/state") return app.state as never;
    if (path === "/api/accounts") return [] as never;
    return new Promise(() => {}) as never;
  });
  resetAttention();
  app.state = structuredClone(STATE);
  route.page = "budget"; route.sub = "";
  // jsdom has no layout, so every element looks hidden to the focus trap's tabbable check; give each a box.
  vi.spyOn(Element.prototype, "getClientRects").mockImplementation(() => [{}] as unknown as DOMRectList);
});
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); });

describe("the attention count", () => {
  it("is one number from one source: the pill, the desktop button, More's row and the sheet's title", async () => {
    render(PhoneHeader); render(TopBar); render(MobileNav); render(ShellSheets);
    const buttons = [await screen.findByRole("button", { name: "2 things need attention" }), await screen.findByRole("button", { name: "2 need you" })];
    expect(buttons[0]).toHaveTextContent(/^2$/);   // the phone's pill, and the computer's button, named by what it says
    expect(currentCount()).toBe(2);
    expect(vi.mocked(api).mock.calls.filter((c) => String(c[0]).startsWith("/api/overview"))).toHaveLength(1);
    await userEvent.click(buttons[0]);
    const sheet = await screen.findByRole("dialog", { name: "Needs attention · 2" });
    expect(within(sheet).getByRole("link", { name: /Rewards Visa/ })).toHaveAttribute("href", "#accounts/connections");
    expect(within(sheet).getByRole("link", { name: /Gym/ })).toHaveAttribute("href", "#recurring?item=7");
  });

  it("is amber while anything needs you, and grey with nothing, when the sheet says so", async () => {
    render(TopBar);
    const button = await screen.findByRole("button", { name: "2 need you" });
    expect(button.querySelector("span")).toHaveClass("bg-warning");
    cleanup(); resetAttention();
    reply = () => fc();
    render(TopBar); render(ShellSheets);
    const none = await screen.findByRole("button", { name: "Nothing needs you" });
    expect(none.querySelector("span")).toHaveClass("bg-ink-3");
    expect(none.querySelector("span")).not.toHaveClass("bg-warning");
    await userEvent.click(none);
    const sheet = await screen.findByRole("dialog", { name: "Needs attention" });
    expect(within(sheet).getByText("Nothing needs attention.")).toBeInTheDocument();
  });

  it("says 1 needs you", async () => {
    reply = () => fc({ missed: [GYM] });
    render(AttentionButton);
    expect(await screen.findByRole("button", { name: "1 needs you" })).toBeInTheDocument();
  });

  it("shows nothing for a reply that isn't a forecast, rather than taking the header down", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    reply = () => ({}) as never;
    render(AttentionButton);
    await vi.waitFor(() => expect(vi.mocked(api).mock.calls.some((c) => String(c[0]).startsWith("/api/overview"))).toBe(true));
    await vi.advanceTimersByTimeAsync(0);
    expect(screen.queryByRole("button")).toBeNull();
    expect(currentCount()).toBeNull();
  });

  it("shows nothing until the count is known", () => {
    reply = () => new Promise(() => {}) as never;
    render(AttentionButton);
    expect(screen.queryByRole("button")).toBeNull();
  });
});

describe("the attention sheet and drawer", () => {
  const openSheet = async () => {
    render(PhoneHeader); render(ShellSheets);
    const pill = await screen.findByRole("button", { name: "2 things need attention" });
    await userEvent.click(pill);
    return { pill, sheet: await screen.findByRole("dialog", { name: /^Needs attention/ }) };
  };

  it("puts a row away into the Put away list below the open ones, and brings it back", async () => {
    const { sheet } = await openSheet();
    expect(within(sheet).queryByText("Put away")).toBeNull();
    await userEvent.click(within(sheet).getByRole("button", { name: "Dismiss Rewards Visa" }));
    expect(saved).toEqual([{ overview_warnings_dismissed: [VISA] }]);
    expect(await within(sheet).findByText("Put away")).toBeInTheDocument();
    expect(screen.getByRole("dialog", { name: "Needs attention · 1" })).toBe(sheet);
    expect(screen.getByRole("button", { name: "1 thing needs attention" })).toBeInTheDocument();
    const lists = within(sheet).getAllByRole("list");
    expect(within(lists[0]).queryByText("Rewards Visa")).toBeNull();
    expect(within(lists.at(-1)!).getByText("Rewards Visa")).toBeInTheDocument();
    await userEvent.click(within(sheet).getByRole("button", { name: "Bring back Rewards Visa" }));
    expect(saved.at(-1)).toEqual({ overview_warnings_dismissed: [] });
    await vi.waitFor(() => expect(within(sheet).queryByText("Put away")).toBeNull());
  });

  it("shows what was put away before it opened", async () => {
    reply = () => TWO([VISA]);
    render(PhoneHeader); render(ShellSheets);
    await userEvent.click(await screen.findByRole("button", { name: "1 thing needs attention" }));
    const sheet = await screen.findByRole("dialog", { name: "Needs attention · 1" });
    expect(within(sheet).getByText("Put away")).toBeInTheDocument();
    expect(within(sheet).getByRole("button", { name: "Bring back Rewards Visa" })).toBeInTheDocument();
  });

  it("is a bottom sheet on a phone and a 400px drawer on the right on a computer", async () => {
    const { sheet } = await openSheet();
    expect(sheet).toHaveClass("inset-x-0", "bottom-0", "md:right-0", "md:w-[400px]");
  });

  it("takes focus, keeps it, closes on Escape and gives it back to the pill", async () => {
    const { pill, sheet } = await openSheet();
    await vi.waitFor(() => expect(sheet).toContainElement(document.activeElement as HTMLElement));
    for (let i = 0; i < 12; i++) {
      await userEvent.tab();
      expect(sheet).toContainElement(document.activeElement as HTMLElement);
    }
    await userEvent.keyboard("{Escape}");
    await vi.waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await vi.waitFor(() => expect(pill).toHaveFocus());
  });

  it("closes when a row takes you to where it's put right, without pulling focus back", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { pill, sheet } = await openSheet();
    const link = within(sheet).getByRole("link", { name: /Gym/ });
    link.addEventListener("click", (e) => e.preventDefault());
    await userEvent.click(link);
    await vi.waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await vi.advanceTimersByTimeAsync(20);
    expect(pill).not.toHaveFocus();
  });

  it("opens from More's Needs attention row, and gives focus back to More", async () => {
    render(MobileNav); render(ShellSheets);
    const more = screen.getByRole("button", { name: "More" });
    await userEvent.click(more);
    const moreSheet = await screen.findByRole("dialog", { name: "More" });
    const row = await within(moreSheet).findByRole("button", { name: "Needs attention, 2 things need attention" });
    expect(row).toHaveTextContent("2");
    await userEvent.click(row);
    const sheet = await screen.findByRole("dialog", { name: "Needs attention · 2" });
    await vi.waitFor(() => expect(screen.queryByRole("dialog", { name: "More" })).not.toBeInTheDocument());
    expect(sheet).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    await vi.waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await vi.waitFor(() => expect(more).toHaveFocus());
  });
});

describe("when loading what needs attention again fails", () => {
  it("marks the count out of date in both headers and the drawer, and Try again clears it", async () => {
    render(PhoneHeader); render(TopBar); render(ShellSheets);
    await screen.findByRole("button", { name: "2 need you" });
    reply = () => { throw new Error("Server unreachable"); };
    app.version++;   // a sync or an edit: the shell loads it again
    const button = await screen.findByRole("button", { name: /^2 need you\s*· out of date$/ });
    expect(button.querySelector("span")).toHaveClass("border-warning");
    expect(button.querySelector("span")).not.toHaveClass("bg-warning");
    const pill = screen.getByRole("button", { name: "2 things need attention, out of date" });
    await userEvent.click(pill);   // opening it tries again, which fails again here
    const sheet = await screen.findByRole("dialog", { name: "Needs attention · 2" });
    const alert = await within(sheet).findByRole("alert");
    expect(alert).toHaveTextContent("Couldn’t refresh · showing what was loaded before");
    expect(alert).toHaveAttribute("title", "Server unreachable");
    expect(within(sheet).getByRole("link", { name: /Gym/ })).toBeInTheDocument();   // the earlier rows stay
    reply = () => fc({ missed: [GYM] });
    await userEvent.click(await within(alert).findByRole("button", { name: "Try again" }));
    await vi.waitFor(() => expect(within(sheet).queryByRole("alert")).toBeNull());
    expect(screen.getByRole("button", { name: "1 needs you" })).not.toHaveAttribute("data-stale");
    expect(screen.getByRole("dialog", { name: "Needs attention · 1" })).toBe(sheet);
  });

  it("says so for a reply that isn't a forecast too", async () => {
    render(TopBar);
    await screen.findByRole("button", { name: "2 need you" });
    reply = () => ({}) as never;
    app.version++;
    expect(await screen.findByRole("button", { name: /out of date$/ })).toHaveAttribute("data-stale");
  });
});

describe("a row put away while what needs attention is loading again", () => {
  it("stays put away when the load, which started before it, answers", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    render(TopBar);
    await screen.findByRole("button", { name: "2 need you" });
    let answer!: (o: Overview) => void;
    reply = () => new Promise<Overview>((r) => { answer = r; }) as never;
    app.version++;
    await vi.waitFor(() => expect(answer).toBeDefined());
    await putAway(VISA);
    expect(await screen.findByRole("button", { name: "1 needs you" })).toBeInTheDocument();
    answer(TWO());   // read before the put-away saved
    await vi.advanceTimersByTimeAsync(0);
    expect(attention.dismissed).toEqual([VISA]);
    expect(currentCount()).toBe(1);
    expect(attention.loading).toBe(false);
  });
});

describe("the Dashboard's forecast", () => {
  it("isn't replaced by an older answer to a load of the shell's still on its way", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let answer!: (o: Overview) => void;
    reply = () => new Promise<Overview>((r) => { answer = r; }) as never;
    render(TopBar);
    await vi.waitFor(() => expect(answer).toBeDefined());
    useForecast(fc({ missed: [GYM], dismissed_warnings: [VISA] }));   // newer: the Dashboard's
    expect(await screen.findByRole("button", { name: "1 needs you" })).toBeInTheDocument();
    answer(TWO());
    await vi.advanceTimersByTimeAsync(0);
    expect(currentCount()).toBe(1);
    expect(screen.getByRole("button", { name: "1 needs you" })).not.toHaveAttribute("data-stale");
  });
});

describe("the headers", () => {
  it.each([["dashboard", "Dashboard"], ["accounts", "Accounts"], ["review", "Transactions"], ["cashflow", "Cash Flow"], ["plan", "Plan"],
    ["cards", "Cards & rewards"], ["setup", "Settings"]])("title %s as %s on a phone and a computer", (page, title) => {
    route.page = page;
    render(PhoneHeader); render(TopBar);
    expect(screen.getAllByTestId("page-title").map((t) => t.textContent)).toEqual([title, title]);
  });

  it("titles a transaction's details \"Transaction\" on a phone, with a back arrow to the list and its filters", async () => {
    route.page = "transactions"; route.sub = "a%7C1"; route.query = "q=rent";
    try {
      render(PhoneHeader); render(TopBar);
      expect(screen.getAllByTestId("page-title").map((t) => t.textContent)).toEqual(["Transaction", "Transactions"]);
      await userEvent.click(screen.getByRole("button", { name: "Back to transactions" }));
      expect(location.hash).toBe("#transactions?q=rent");   // opened from a link, not a step this page added: to the list
    } finally { route.sub = ""; route.query = ""; }
  });

  it("shows the sync line on the phone's Dashboard header only", () => {
    route.page = "dashboard";
    const { unmount } = render(PhoneHeader);
    expect(screen.getByText(/^Synced \d{1,2}:\d{2} [AP]M$/)).toHaveClass("text-ink-3");
    unmount();
    route.page = "budget";
    render(PhoneHeader);
    expect(screen.queryByText(/^Synced/)).toBeNull();
  });

  it("links a sync problem on the Dashboard header to the connections", () => {
    route.page = "dashboard";
    app.state = { ...STATE, last_log: { ok: false, message: "Down" } };
    render(PhoneHeader);
    expect(screen.getByRole("link", { name: "Last sync failed" })).toHaveAttribute("href", "#accounts/connections");
  });

  it("opens Which card? with today's best-card finder, one tap from either header", async () => {
    render(PhoneHeader); render(TopBar); render(ShellSheets);
    await userEvent.click(screen.getByRole("button", { name: "Which card?" }));
    expect(await screen.findByRole("dialog", { name: "Which card?" })).toBeInTheDocument();
    expect(shell.open).toBe("which");
    await userEvent.keyboard("{Escape}");
    await vi.waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await userEvent.click(screen.getByRole("button", { name: "Which card to use" }));
    expect(await screen.findByRole("dialog", { name: "Which card?" })).toBeInTheDocument();
  });

  it("opens Which card? on the best card for anything, naming each card's owner when they belong to more than one person, with no store to pick", async () => {
    const row = (id: number, owner: string, product: string) => ({ id, owner, product, issuer: "chase", multiplier: 3, currency: "points", cents: 1.5, return_pct: 4.5,
      value: null, bonus: null, needs_portal: false, portal_name: null, portal_option: null, note: null });
    const base = vi.mocked(api).getMockImplementation()!;
    vi.mocked(api).mockImplementation((async (path: string, opts?: { method?: string; body?: unknown }) =>
      path.startsWith("/api/churning/best") ? { cards: [row(1, "Alex", "Sapphire Preferred"), row(2, "Sam", "Freedom Flex")] } : base(path, opts as never)) as never);
    render(TopBar); render(ShellSheets);
    await userEvent.click(screen.getByRole("button", { name: "Which card?" }));
    const dialog = await screen.findByRole("dialog", { name: "Which card?" });
    await within(dialog).findByText("Sapphire Preferred");
    expect(within(dialog).getByLabelText(/^Category of the purchase(:|$)/)).toHaveTextContent("Anything (base rates)");
    const rows = within(dialog).getAllByRole("listitem");
    expect(rows[0]).toHaveTextContent("· Alex");
    expect(rows[1]).toHaveTextContent("· Sam");
    expect(within(dialog).queryByText(/Wrong store/)).toBeNull();
    const asked = vi.mocked(api).mock.calls.map((c) => c[0]).filter((p) => p.startsWith("/api/churning/best"));
    expect(asked).toEqual(["/api/churning/best?category=&owner=&amount="]);
  });

  it("opens Add a transaction from the top bar", async () => {
    render(TopBar); render(ShellSheets);
    await userEvent.click(screen.getByRole("button", { name: "Add" }));
    expect(await screen.findByRole("dialog", { name: "Add a transaction" })).toBeInTheDocument();
    expect(vi.mocked(api).mock.calls.map((c) => c[0])).toContain("/api/accounts");
  });

  it("takes Search to Transactions' search field", async () => {
    render(TopBar);
    await userEvent.click(screen.getByRole("button", { name: "Search transactions" }));
    expect(location.hash).toBe("#transactions");
    const main = document.createElement("main");
    main.innerHTML = `<input type="search" aria-label="Search transactions">`;
    document.body.append(main);
    await vi.waitFor(() => expect(main.querySelector("input")).toHaveFocus());
    main.remove();
  });

  it("closes a transaction's details first when they're a page (under 1200 px), so Search reaches the list's field", async () => {
    vi.spyOn(window, "matchMedia").mockImplementation((q) => ({ matches: q === "(max-width: 1199px)", media: q,
      addEventListener: () => {}, removeEventListener: () => {} }) as unknown as MediaQueryList);
    history.replaceState(null, "", "/#transactions/a?q=blue");
    route.page = "transactions"; route.sub = "a"; route.query = "q=blue";
    const main = document.createElement("main");
    main.innerHTML = `<input type="search" aria-label="Search transactions">`;
    document.body.append(main);
    onTestFinished(() => main.remove());
    render(TopBar);
    await userEvent.click(screen.getByRole("button", { name: "Search transactions" }));
    await vi.waitFor(() => expect(location.hash).toBe("#transactions?q=blue"));
    await vi.waitFor(() => expect(main.querySelector("input")).toHaveFocus());
  });

  it("leaves the details beside the list open on a computer (1200 px and up), where the list's field is in view", async () => {
    vi.spyOn(window, "matchMedia").mockImplementation((q) => ({ matches: false, media: q,
      addEventListener: () => {}, removeEventListener: () => {} }) as unknown as MediaQueryList);
    history.replaceState(null, "", "/#transactions/a");
    route.page = "transactions"; route.sub = "a"; route.query = "";
    const main = document.createElement("main");
    main.innerHTML = `<input type="search" aria-label="Search transactions">`;
    document.body.append(main);
    onTestFinished(() => main.remove());
    render(TopBar);
    await userEvent.click(screen.getByRole("button", { name: "Search transactions" }));
    await vi.waitFor(() => expect(main.querySelector("input")).toHaveFocus());
    expect(location.hash).toBe("#transactions/a");
  });
});

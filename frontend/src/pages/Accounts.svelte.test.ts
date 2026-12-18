// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor, within } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", () => ({ api: vi.fn(), newPage: vi.fn() }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));
vi.mock("$lib/app.svelte", () => ({ app: { state: { brands: {}, connected: true }, version: 0 }, refreshState: vi.fn(), reload: vi.fn(), syncNow: vi.fn() }));

import { api } from "$lib/api";
import { app, syncNow } from "$lib/app.svelte";
import Accounts from "./Accounts.svelte";

const day = (n: number) => new Date(Date.UTC(2026, 8, 30 - n)).toISOString().slice(0, 10);
const nw = (history: { date: string; net: number }[], change: Record<string, number | null>) => ({
  today: "2026-09-30", net: 5000, assets: 5500, liabilities: 500,
  history: history.map((h) => ({ ...h, assets: h.net, liabilities: 0 })), first_snapshot: history[0]?.date ?? null, change,
  assets_list: [], loan_accounts: [], realie: { configured: false, used: 0, limit: 0 }, excluded: [],
  groups: [{ key: "cash", label: "Cash", side: "asset", total: 5500, items: [{ type: "account", id: "chk", name: "Checking", org: "Sample Bank", value: 5500 }] },
    { key: "credit", label: "Credit cards", side: "liability", total: 500, items: [{ type: "account", id: "cc", name: "Rewards Visa", org: "Sample Card Co", value: 500 }] }],
});
const none = { "30d": null, "90d": null, "1y": null };
const plain = (el: Element) => el.textContent!.replace(/\u00a0/g, " ").replace(/\s+/g, " ").trim();
const change = async () => plain(await screen.findByTestId("nw-change"));
let plaid: unknown = { items: [] };
const serve = (body: unknown) => vi.mocked(api).mockImplementation((async (path: string) =>
  (path === "/api/networth" ? body : path === "/api/plaid/status" ? plaid : {})) as never);
const chartLabel = (container: HTMLElement) => container.querySelector("[data-testid=accounts-networth] svg[role=slider]")!.getAttribute("aria-label")!.replace(/\u00a0/g, " ");

beforeEach(() => {
  vi.mocked(api).mockReset();
  vi.mocked(syncNow).mockReset();
  plaid = { items: [] };
  app.state = { brands: {}, connected: true } as never;
});

describe("the Net worth card", () => {
  it("switches the change figure and the chart's range, and offers only the ranges with data", async () => {
    const history = [365, 200, 90, 60, 30, 10, 0].map((n, i) => ({ date: day(n), net: 1000 + i * 500 }));
    serve(nw(history, { "30d": 300, "90d": 1200, "1y": null }));
    const { container } = render(Accounts);
    expect(await change()).toBe("+$300 (6.4%) over 1 month");
    expect(screen.getByTestId("nw-change").firstElementChild).toHaveClass("text-positive");
    const range = screen.getByRole("group", { name: "Net worth range" });
    expect(within(range).getAllByRole("button").map((b) => b.textContent)).toEqual(["1M", "3M"]);
    expect(within(range).getByRole("button", { name: "1M" })).toHaveAttribute("aria-pressed", "true");
    const before = chartLabel(container);
    await userEvent.click(within(range).getByRole("button", { name: "3M" }));
    await waitFor(async () => expect(await change()).toBe("+$1,200 (31.6%) over 3 months"));
    expect(chartLabel(container)).not.toBe(before);
    expect(within(range).getByRole("button", { name: "3M" })).toHaveAttribute("aria-pressed", "true");
  });

  it("shows no range choice when only one range has data", async () => {
    serve(nw([60, 30, 10, 0].map((n, i) => ({ date: day(n), net: 1000 + i * 500 })), { "30d": 300, "90d": null, "1y": null }));
    render(Accounts);
    expect(await change()).toBe("+$300 (6.4%) over 1 month");
    expect(screen.queryByRole("group", { name: "Net worth range" })).not.toBeInTheDocument();
  });

  it("says since when the change really is, when the snapshot it's measured from is older than the range", async () => {
    const history = [400, 51, 31, 0].map((n, i) => ({ date: day(n), net: 1000 + i * 500 }));
    serve({ ...nw(history, { "30d": 300, "90d": 1200, "1y": 2000 }), change_since: { "30d": day(51), "90d": null, "1y": null } });
    render(Accounts);
    await userEvent.click(await screen.findByRole("button", { name: "1M" }));
    expect(await change()).toBe("+$300 (6.4%) since Aug 10");
  });

  it("shows no change when the ranges have too little history, and says the history builds up with only today's", async () => {
    serve(nw([{ date: "2026-09-29", net: 5000 }, { date: "2026-09-30", net: 5100 }], none));
    const { unmount } = render(Accounts);
    expect(await screen.findByTestId("nw-headline")).toHaveTextContent("$5,000");
    expect(screen.queryByTestId("nw-change")).toBeNull();
    unmount();
    serve(nw([{ date: "2026-09-30", net: 5000 }], none));
    const { container } = render(Accounts);
    expect(await screen.findByTestId("nw-no-history")).toHaveTextContent("History builds up each day you open Runway");
    expect(container.querySelector("[data-testid=accounts-networth] svg[role=img]")).toBeNull();
  });

  it("shows a loss in the warning tone with a real minus, and no percentage when net worth started at or below zero", async () => {
    serve(nw([40, 30, 0].map((n, i) => ({ date: day(n), net: 6000 - i * 500 })), { "30d": -1000, "90d": null, "1y": null }));
    const { unmount } = render(Accounts);
    expect(await change()).toBe("−$1,000 (16.7%) over 1 month");
    expect(screen.getByTestId("nw-change").firstElementChild).toHaveClass("text-warning");
    unmount();
    serve(nw([40, 30, 0].map((n) => ({ date: day(n), net: 100 })), { "30d": 6000, "90d": null, "1y": null }));
    render(Accounts);
    expect(await change()).toBe("+$6,000 over 1 month");
  });

  it("starts the chart where the change is measured from, so a sparse history doesn't fall back to all of it", async () => {
    const history = [400, 31, 0].map((n, i) => ({ date: day(n), net: 1000 + i * 500 }));
    serve({ ...nw(history, { "30d": 500, "90d": 1500, "1y": 1500 }), change_since: { "30d": day(31), "90d": day(400), "1y": day(400) } });
    const { container } = render(Accounts);
    await userEvent.click(await screen.findByRole("button", { name: "1M" }));
    await waitFor(() => expect(chartLabel(container)).toBe("Net worth: from $1,500.00 on Aug 30, 2026 to $2,000.00 on Sep 30, 2026"));
    await userEvent.click(screen.getByRole("button", { name: "1Y" }));
    await waitFor(() => expect(chartLabel(container)).toBe("Net worth: from $1,000.00 on Aug 26, 2025 to $2,000.00 on Sep 30, 2026"));
  });

  it("steps through the history's days from the keyboard, reading each day's net worth", async () => {
    serve(nw([30, 20, 10, 0].map((n, i) => ({ date: day(n), net: 1000 + i * 500 })), { "30d": 1500, "90d": null, "1y": null }));
    render(Accounts);
    const chart = await screen.findByRole("slider");
    expect(chart).toHaveAttribute("tabindex", "0");
    const said = () => chart.getAttribute("aria-valuetext")!.replace(/\u00a0/g, " ");
    expect(said()).toBe("Sep 30, 2026: $2,500.00");
    chart.focus();
    await userEvent.keyboard("{ArrowLeft}");
    expect(said()).toBe("Sep 20, 2026: $2,000.00");
    expect(screen.getByText("$2,000.00", { selector: "[data-readout]" })).toBeInTheDocument();
    await userEvent.keyboard("{Home}");
    expect(said()).toBe("Aug 31, 2026: $1,000.00");
  });

  it("shows assets and liabilities, with a bar of one against the other", async () => {
    serve(nw([], none));
    render(Accounts);
    const card = await screen.findByTestId("accounts-networth");
    expect(plain(card)).toMatch(/Assets ?\$5,500 Liabilities ?\$500$/);
    expect(within(card).getByRole("img", { name: "Assets and liabilities: Assets 92%, Liabilities 8%" })).toBeInTheDocument();
  });
});

describe("the cards by type", () => {
  const acct = (id: string, value: number, org = "Sample Bank") => ({ type: "account", id, name: `Account ${id}`, value, org });

  it("has a card a type with its total and its accounts, the total the sum of them", async () => {
    serve({ ...nw([], none), groups: [
      { key: "cash", label: "Cash", side: "asset", total: 1500.5, items: [acct("a", 1000.25), acct("b", 500.25)] },
      { key: "investments", label: "Investments", side: "asset", total: 2000, items: [acct("i", 2000, "Sample Brokerage Co")] },
      { key: "credit", label: "Credit cards", side: "liability", total: 300, items: [acct("c", 300, "Sample Card Co")] },
    ] });
    const { container } = render(Accounts);
    await screen.findByTestId("accounts-networth");
    const cards = [...container.querySelectorAll("section[data-group]")] as HTMLElement[];
    expect(cards.map((c) => c.dataset.group)).toEqual(["cash", "investments", "credit"]);
    const cash = within(cards[0]);
    expect(cash.getByRole("heading", { name: "Cash" })).toBeInTheDocument();
    expect(plain(cards[0])).toMatch(/^Cash \$1,501/);
    expect(cash.getAllByRole("button").map((b) => plain(b))).toEqual(["Account a Sample Bank , $1,000.25", "Account b Sample Bank , $500.25"]);
    expect(screen.getByRole("link", { name: "Investments, open the Investments page" })).toHaveAttribute("href", "#investments");
  });

  it("shows a type whose total is below zero with a minus", async () => {
    serve({ ...nw([], none), groups: [
      { key: "cash", label: "Cash", side: "asset", total: -250.4, items: [acct("a", 100), acct("b", -350.4)] },
      { key: "credit", label: "Credit cards", side: "liability", total: -75, items: [acct("c", -75, "Sample Card Co")] },
    ] });
    const { container } = render(Accounts);
    await screen.findByTestId("accounts-networth");
    const cards = [...container.querySelectorAll("section[data-group]")] as HTMLElement[];
    expect(plain(cards[0])).toMatch(/^Cash −\$250 /);
    expect(plain(cards[1])).toMatch(/^Credit cards −\$75 /);
  });

  it("leaves out a type with nothing in it, and debts all paid off", async () => {
    const card = (id: string) => ({ type: "account", id, name: `Card ${id}`, value: 0, org: "Sample Card Co" });
    serve({ ...nw([], none), liabilities: 0, groups: [
      { key: "cash", label: "Cash", side: "asset", total: 5500, items: [acct("c", 5500)] },
      { key: "home", label: "Real estate", side: "asset", total: 0, items: [] },
      { key: "credit", label: "Credit cards", side: "liability", total: 0, items: [card("a"), card("b")] },
    ] });
    const { container } = render(Accounts);
    await screen.findByTestId("accounts-networth");
    expect([...container.querySelectorAll("section[data-group]")].map((c) => (c as HTMLElement).dataset.group)).toEqual(["cash"]);
  });

  it("flags an account whose Plaid login needs you again, with Reconnect to the bank connections", async () => {
    plaid = { items: [
      { item_id: "i1", error: "ITEM_LOGIN_REQUIRED", bank: true, products: [], accounts: [{ id: "p1", type: "credit", account_id: "cc" }] },
      { item_id: "i2", error: "INSTITUTION_DOWN", bank: true, products: [], accounts: [{ id: "p2", type: "depository", account_id: "chk" }] },
    ] };
    serve(nw([], none));
    render(Accounts);
    const link = await screen.findByRole("link", { name: "Reconnect Rewards Visa" });
    expect(link).toHaveAttribute("href", "#accounts/connections?item=i1");   // opens that login's row in Connections
    expect(link.closest("li")).toHaveTextContent("Needs reconnecting");
    expect(screen.queryByRole("link", { name: "Reconnect Checking" })).toBeNull();
  });

  it("shows the rows without the flag when Plaid's status can't be read", async () => {
    vi.mocked(api).mockImplementation((async (path: string) => {
      if (path === "/api/plaid/status") throw new Error("down");
      return path === "/api/networth" ? nw([], none) : {};
    }) as never);
    render(Accounts);
    expect(await screen.findByRole("button", { name: /^Rewards Visa\b/ })).toBeInTheDocument();
    expect(screen.queryByText("Reconnect")).toBeNull();
  });

  it("names an account's kind in words in the list of accounts left out, and lets a long name shrink", async () => {
    const name = "Custodial account with a very long name that cannot fit on a phone";
    serve({ ...nw([], none), excluded: [{ id: "x", name, org: "Some institution", kind: "credit", balance: 20 }] });
    render(Accounts);
    await userEvent.click(await screen.findByRole("button", { name: "Show" }));
    expect(screen.getByText("Some institution · Credit card")).toBeInTheDocument();
    const again = screen.getByRole("button", { name: /Count .* in net worth again/ });
    expect((again.closest("li") as HTMLElement).querySelector("span.min-w-0")).toHaveTextContent(name);
    expect(again.parentElement).toHaveClass("shrink-0");
  });
});

describe("the actions", () => {
  it("syncs, adds an asset and opens the bank connections", async () => {
    serve(nw([], none));
    render(Accounts);
    const bar = await screen.findByTestId("accounts-actions");
    await userEvent.click(within(bar).getByRole("button", { name: "Sync now" }));
    expect(syncNow).toHaveBeenCalledOnce();
    expect(within(bar).getByRole("link", { name: "Connections" })).toHaveAttribute("href", "#accounts/connections");
    await userEvent.click(within(bar).getByRole("button", { name: "Add an asset" }));
    expect(await screen.findByRole("dialog", { name: "Add a home" })).toBeInTheDocument();
  });

  it("has no Sync now without a bank connected", async () => {
    app.state = { brands: {}, connected: false } as never;
    serve({ ...nw([], none), assets_list: [{ id: 1, name: "House", kind: "home", current_value: 300000 }] });
    render(Accounts);
    const bar = await screen.findByTestId("accounts-actions");
    expect(within(bar).queryByRole("button", { name: "Sync now" })).toBeNull();
  });
});

describe("before a bank is connected", () => {
  it("asks you to connect one, and can still add an asset by hand", async () => {
    app.state = { brands: {}, connected: false } as never;
    serve({ ...nw([], none), groups: [] });
    render(Accounts);
    expect(await screen.findByText("Connect a bank to track your net worth")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Connect a bank" })).toHaveAttribute("href", "#accounts/connections");
    expect(screen.queryByTestId("accounts-networth")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Add an asset by hand" }));
    expect(await screen.findByText("Add a home")).toBeInTheDocument();
  });

  it("shows the page as usual when assets are tracked by hand", async () => {
    app.state = { brands: {}, connected: false } as never;
    serve({ ...nw([], none), assets_list: [{ id: 1, name: "House", kind: "home", current_value: 300000 }] });
    render(Accounts);
    expect(await screen.findByTestId("accounts-networth")).toBeInTheDocument();
    expect(screen.queryByText("Connect a bank to track your net worth")).not.toBeInTheDocument();
  });
});

describe("a load that fails", () => {
  it("offers Try again when nothing has loaded", async () => {
    vi.mocked(api).mockImplementation((async (path: string) => { if (path === "/api/networth") throw new Error("Server down"); return {}; }) as never);
    render(Accounts);
    expect(await screen.findByText("Something went wrong: Server down")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("keeps the numbers under a Couldn't refresh line on a reload, and Retry brings the new ones", async () => {
    const first = nw([], none);
    let fail = false;
    vi.mocked(api).mockImplementation((async (path: string) => {
      if (path === "/api/networth") { if (fail) throw new Error("Server down"); return first; }
      return {};
    }) as never);
    render(Accounts);
    await screen.findByTestId("nw-headline");
    expect(screen.queryByTestId("refresh-failed")).toBeNull();
    fail = true;
    await userEvent.click(screen.getByRole("button", { name: /^Checking\b.*\$5,500\.00$/ }));
    await userEvent.click(await screen.findByRole("switch", { name: "Count in net worth" }));
    const banner = await screen.findByTestId("refresh-failed");
    expect(banner).toHaveTextContent("Couldn’t refresh · showing earlier numbers");
    expect(banner).toHaveAttribute("title", "Server down");
    expect(screen.getByTestId("nw-headline")).toHaveTextContent("$5,000");
    fail = false;
    await fireEvent.click(within(banner).getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(screen.queryByTestId("refresh-failed")).toBeNull());
  });
});

// Accounts › Connections (#accounts/connections): the bank connections that were Settings → Accounts.
const connections = (fail: string[] = [], hold: string[] = []) => vi.mocked(api).mockImplementation((async (path: string) => {
  if (hold.includes(path)) return new Promise(() => {});
  if (fail.includes(path)) throw new Error(`${path} broke`);
  if (path === "/api/accounts") return [{ id: "chk", name: "Checking", kind: "checking", balance: 100 }];
  if (path === "/api/accounts/deleted") return [];
  if (path === "/api/plaid/status") return { configured: false, env: "production", client_id: "", items: [] };
  if (path === "/api/networth") throw new Error("the Connections tab doesn't need net worth");
  return {};
}) as never);

describe("the Accounts and Connections tabs", () => {
  it("switches between Accounts and Connections, each a route of its own", async () => {
    serve(nw([], none));
    const { unmount } = render(Accounts);
    const tabs = screen.getByRole("navigation", { name: "Accounts" });
    expect(within(tabs).getByRole("link", { name: "Accounts" })).toHaveAttribute("href", "#accounts");
    expect(within(tabs).getByRole("link", { name: "Accounts" })).toHaveAttribute("aria-current", "page");
    expect(within(tabs).getByRole("link", { name: "Connections" })).toHaveAttribute("href", "#accounts/connections");
    expect(await screen.findByTestId("accounts-networth")).toBeInTheDocument();
    expect(screen.queryByText("Bank connections")).toBeNull();
    unmount();
    vi.mocked(api).mockClear();
    connections();
    render(Accounts, { sub: "connections" });
    expect(screen.getByRole("link", { name: "Connections" })).toHaveAttribute("aria-current", "page");
    expect(await screen.findByText("Checking")).toBeInTheDocument();
    expect(screen.getByText("Bank connections")).toBeInTheDocument();
    expect(screen.queryByTestId("accounts-networth")).toBeNull();
    expect(vi.mocked(api).mock.calls.map(([p]) => p)).not.toContain("/api/networth");
  });

  it("shows the ways to connect a bank on Connections without waiting for the accounts, and keeps them if those fail", async () => {
    connections([], ["/api/accounts"]);
    const { unmount } = render(Accounts, { sub: "connections" });
    expect(await screen.findByRole("button", { name: "Connect a bank" })).toBeInTheDocument();
    expect(screen.getAllByText("Loading…").length).toBeGreaterThan(0);
    unmount();
    connections(["/api/accounts"]);
    render(Accounts, { sub: "connections" });
    expect(await screen.findByText(/Your accounts didn’t load/)).toBeInTheDocument();
    expect(screen.getByText("/api/accounts broke")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Connect a bank" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("asks for the accounts once", async () => {
    connections();
    render(Accounts, { sub: "connections" });
    await screen.findByText("Checking");
    expect(vi.mocked(api).mock.calls.map(([p]) => p).filter((p) => p === "/api/accounts")).toHaveLength(1);
  });

  it("waits with a skeleton shaped like a list of rows", async () => {
    connections([], ["/api/accounts"]);
    render(Accounts, { sub: "connections" });
    const waiting = (await screen.findByText("Loading…")).closest("[role=status]")!;
    expect(waiting.querySelectorAll(".group-list > .cell")).toHaveLength(5);
    expect(screen.queryByText("Checking")).toBeNull();
  });
});

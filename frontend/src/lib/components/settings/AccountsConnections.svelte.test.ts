// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor, within } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", () => ({ api: vi.fn(), newPage: vi.fn() }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));
vi.mock("$lib/app.svelte", () => ({
  app: { state: { simplefin: false, last_log: null }, version: 0 },
  reload: vi.fn(), refreshState: vi.fn(),
}));
vi.mock("./plaid.svelte", () => ({
  plaidSession: { last: null }, connectPlaid: vi.fn(async () => {}), openPlaidLink: vi.fn(), matchPlaidAccount: vi.fn(),
}));

import { api } from "$lib/api";
import { app, refreshState, reload } from "$lib/app.svelte";
import { toast } from "svelte-sonner";
import AccountsSection from "./AccountsSection.svelte";
import OptionalServices from "./OptionalServices.svelte";
import { connectPlaid } from "./plaid.svelte";
import type { PlaidItem, PlaidStatus, SettingsAccount } from "./types";

const item = (over: Partial<PlaidItem> = {}): PlaidItem => ({
  item_id: "it1", institution_name: "Chase", products: ["transactions"], bank: true, last_sync: "2026-09-30 15:00:00",
  accounts: [{ id: `${over.item_id ?? "it1"}-pa1`, name: "Freedom", type: "credit", account_id: null }], ...over });
const status = (items: PlaidItem[] = [], over: Partial<PlaidStatus> = {}): PlaidStatus => ({ configured: true, env: "production", client_id: "cid", items, last_inv_sync: null, syncing: false, inv_accounts: 0, simplefin_connected: false, simplefin_last_sync: null, simplefin_seen: [], ...over });
let statuses: Record<string, unknown> = {};
const serve = (st: PlaidStatus | Error) => vi.mocked(api).mockImplementation(async (path: string) => {
  if (path in statuses) return statuses[path];
  if (path === "/api/plaid/status") { if (st instanceof Error) throw st; return st; }
  if (path === "/api/retail") throw new Error("The store imports' status didn't load");
  if (path.endsWith("/status")) return statuses[path] ?? {};
  return { ok: true, new: 3 };
});
const acct = (id: string, org: string | null, provider = "simplefin"): SettingsAccount => ({ id, name: id, kind: "checking", org, provider });
const state = app.state as unknown as Record<string, unknown>;
// Accounts › Connections with the ways to connect a bank open (they start closed once a bank is connected).
async function renderPage(props: { accounts?: SettingsAccount[] } = {}) {
  const r = render(AccountsSection, { accounts: props.accounts ?? [] });
  render(OptionalServices);
  const open = screen.getByRole("button", { name: "Connect a bank" });
  if (open.getAttribute("aria-expanded") === "false") await fireEvent.click(open);
  return r;
}
const NAMES = "details > summary [data-service]";
const card = (name: string) => [...document.querySelectorAll(NAMES)].find((e) => e.textContent === name)!.closest("details") as HTMLDetailsElement;
const badge = (name: string) => card(name).querySelector("summary [data-status]")!;

beforeEach(() => {
  vi.mocked(api).mockReset(); vi.mocked(reload).mockClear(); vi.mocked(connectPlaid).mockClear(); vi.mocked(toast.error).mockClear();
  vi.mocked(refreshState).mockReset();
  state.simplefin = false; state.last_log = null; state.sync_warnings = []; state.simplefin_warnings = []; state.connected = false; statuses = {};
  for (const k of ["ai_configured", "ollama_url", "ollama_model", "ollama_model_default", "finnhub_configured", "realie_configured", "logodev_configured",
    "last_llm_error"]) delete state[k];
});

describe("Accounts › Connections, connecting a bank", () => {
  it("has a row per service, banks first: before a bank, SimpleFIN and Plaid side by side, collapsed, SimpleFIN recommended", async () => {
    serve(status([], { configured: false, client_id: "" }));
    await renderPage();
    await screen.findByText(/Plaid needs API keys first/);
    expect([...document.querySelectorAll(NAMES)].map((e) => e.textContent)).toEqual(
      ["SimpleFIN", "Plaid", "Store imports", "AI categorization", "Email receipts", "Store lookup", "Home values", "Live stock prices",
        "Merchant and bank logos"]);
    expect(card("SimpleFIN").open).toBe(false);
    expect(card("Plaid").open).toBe(false);
    expect(within(card("SimpleFIN").querySelector("summary")!).getByText("Recommended")).toBeInTheDocument();
    expect(within(card("SimpleFIN").querySelector("summary")!).getByText("Easiest · about $15 a year")).toBeInTheDocument();
    expect(within(card("Plaid").querySelector("summary")!).queryByText("Recommended")).toBeNull();
    expect(within(card("Plaid").querySelector("summary")!).getByText("Needs your own Plaid developer keys")).toBeInTheDocument();
    expect(badge("SimpleFIN")).toHaveTextContent("Not set");
    expect(badge("Plaid")).toHaveTextContent("Not set");
    expect(within(card("SimpleFIN")).getByLabelText("SimpleFIN setup token")).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Ways to connect a bank" }).firstElementChild).toBe(card("SimpleFIN"));
    expect(screen.getByText("No banks connected yet.")).toBeInTheDocument();
  });

  it("opens one way to add a bank at a time", async () => {
    serve(status());
    await renderPage();
    await screen.findByRole("button", { name: "Connect a bank or card" });
    await userEvent.click(within(card("SimpleFIN")).getByText("SimpleFIN"));
    expect(card("SimpleFIN").open).toBe(true);
    await userEvent.click(within(card("Plaid")).getByText("Plaid"));
    await waitFor(() => expect(card("SimpleFIN").open).toBe(false));
    expect(card("Plaid").open).toBe(true);
    await userEvent.click(within(card("AI categorization")).getByText("AI categorization"));
    expect(card("Plaid").open).toBe(true);
  });

  it("drops the Recommended tag once a bank is connected, and says Plaid's keys are saved before its first bank", async () => {
    state.connected = true; state.simplefin = true;
    serve(status([]));
    await renderPage();
    await waitFor(() => expect(badge("Plaid")).toHaveTextContent("Keys saved"));
    expect(badge("Plaid")).toHaveAttribute("data-status", "off");
    expect(within(card("SimpleFIN")).queryByText("Recommended")).toBeNull();
  });

  it("keeps the rows collapsed once a bank is connected, with where each one stands", async () => {
    state.connected = true; state.simplefin = true; state.last_log = { at: "2026-09-30T14:00:00+00:00", ok: true, message: "12 new" };
    serve(status([item(), item({ item_id: "it2", institution_name: "Fidelity" })]));
    await renderPage();
    await waitFor(() => expect(badge("Plaid")).toHaveTextContent("2 connections"));
    expect(card("SimpleFIN").open).toBe(false);
    expect(card("Plaid").open).toBe(false);
    expect(badge("SimpleFIN")).toHaveTextContent("Connected");
  });

  it("shows SimpleFIN's last sync and which banks it brings in", async () => {
    state.simplefin = true; state.last_log = { at: "2026-09-30T14:00:00+00:00", ok: true, message: "12 new" };
    serve(status());
    await renderPage({ accounts: [acct("sf1", "Discover"), acct("sf2", "Ally Bank"), acct("sf3", "Ally Bank"), acct("pl:x", "Chase"),
      acct("sf4", "Amex", "plaid")] });
    const sf = card("SimpleFIN");
    expect(badge("SimpleFIN")).toHaveTextContent("Connected");
    expect(within(sf).getByText(/^Last sync Sep 30, 10:00\sAM · 12 new$/)).toBeInTheDocument();
    expect(within(sf).getByText(/^3 accounts from Ally Bank, Discover$/)).toBeInTheDocument();
    expect(within(sf).queryByRole("link", { name: "Manage in Accounts" })).toBeNull();
    expect(within(sf).queryByLabelText("SimpleFIN setup token")).toBeNull();
    await userEvent.click(within(sf).getByRole("button", { name: "Replace the setup token" }));
    expect(within(sf).getByLabelText("SimpleFIN setup token")).toBeInTheDocument();
  });

  it("says plainly when the last sync failed, with SimpleFIN's words under Details, and shows a bank's message as it is", async () => {
    state.simplefin = true; state.last_log = { at: "2026-09-30 14:00:00", ok: false, message: "HTTP 502 from bridge" };
    serve(status());
    const { unmount } = await renderPage();
    expect(await screen.findByText(/The last sync didn’t finish/)).toHaveClass("text-warning");
    const raw = screen.getByText("HTTP 502 from bridge");
    expect(raw.closest("details")).not.toHaveAttribute("open");
    expect(within(raw.closest("details")!).getByText("Details")).toBeInTheDocument();
    expect(badge("SimpleFIN")).toHaveTextContent("Needs attention");
    expect(badge("SimpleFIN")).toHaveClass("text-warning");
    expect(card("SimpleFIN").open).toBe(true);
    expect(screen.getByText(/^Last sync Sep 30, 10:00\sAM$/)).toBeInTheDocument();
    unmount();
    state.last_log = { at: "2026-09-30T14:00:00+00:00", ok: true, message: "2 new transactions · bank messages: Chase: log in again" };
    state.sync_warnings = ["Chase: log in again"]; state.simplefin_warnings = ["Chase: log in again"];
    await renderPage();
    expect(await screen.findByText("Chase: log in again")).toHaveClass("text-warning");
    expect(screen.getByText(/^Last sync Sep 30, 10:00\sAM · 2 new transactions$/)).toBeInTheDocument();
  });

  it("connects through SimpleFIN with a setup token, then shows the accounts it brought in", async () => {
    location.hash = "#accounts/connections";
    serve(status());
    await renderPage();
    const sf = card("SimpleFIN");
    await userEvent.type(within(sf).getByLabelText("SimpleFIN setup token"), "tok123");
    await userEvent.click(within(sf).getByRole("button", { name: "Connect and sync" }));
    await waitFor(() => expect(api).toHaveBeenCalledWith("/api/connect", { method: "POST", body: { token: "tok123" } }));
    expect(api).toHaveBeenCalledWith("/api/sync", { method: "POST" });
    await waitFor(() => expect(reload).toHaveBeenCalled());
    expect(toast.success).toHaveBeenCalledWith("Connected · 3 transactions imported");
  });

  it("stays where it is when the setup token is replaced", async () => {
    location.hash = "#accounts/connections";
    state.connected = true; state.simplefin = true;
    serve(status());
    await renderPage();
    const sf = card("SimpleFIN");
    await userEvent.click(within(sf).getByRole("button", { name: "Replace the setup token" }));
    await userEvent.type(within(sf).getByLabelText("SimpleFIN setup token"), "tok456");
    await userEvent.click(within(sf).getByRole("button", { name: "Connect and sync" }));
    await waitFor(() => expect(reload).toHaveBeenCalled());
    expect(location.hash).toBe("#accounts/connections");
  });

  it("lists each Plaid connection as a row of Bank connections, with Sync, Remove and Reconnect, its problem on its own row", async () => {
    state.connected = true;
    serve(status([item(), item({ item_id: "it2", institution_name: "Fidelity", bank: false, products: ["investments"], accounts: [] }),
      item({ item_id: "it3", institution_name: "Amex", error: "ITEM_LOGIN_REQUIRED" })]));
    await renderPage();
    expect(await screen.findByText("Chase", { selector: "[data-bank]" })).toBeInTheDocument();
    const rows = [...document.querySelectorAll("details[data-connection]")];
    expect(rows.map((r) => r.querySelector("[data-bank]")!.textContent)).toEqual(["Amex", "Chase", "Fidelity"]);
    expect(within(card("Plaid")).queryByText("Chase")).toBeNull();
    expect(within(rows[2] as HTMLElement).getByText("investments")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Sync" })).toHaveLength(2);
    expect(within(rows[0] as HTMLElement).getByRole("button", { name: "Reconnect" })).toBeInTheDocument();
    expect(rows[0].querySelector("summary [data-status]")).toHaveTextContent("Reconnect");
    expect(screen.getAllByRole("button", { name: "Remove" })).toHaveLength(3);
    expect(badge("Plaid")).toHaveTextContent("3 connections");
    expect(badge("Plaid")).toHaveAttribute("data-status", "on");
    expect(card("Plaid").open).toBe(false);
  });

  it("keeps a Plaid connection's error off SimpleFIN: its row and its pill are SimpleFIN's own", async () => {
    state.connected = true; state.simplefin = true; state.last_log = { at: "2026-09-30T14:00:00+00:00", ok: true, message: "0 new transactions · bank messages: Amex: Plaid: none (NO_ACCOUNTS)" };
    state.sync_warnings = ["Amex: Plaid: No valid accounts were found at the financial institution. (NO_ACCOUNTS)"];
    state.simplefin_warnings = [];
    serve(status([item({ item_id: "it3", institution_name: "Amex", error: "NO_ACCOUNTS", accounts: [] })]));
    await renderPage();
    await screen.findByText("Amex", { selector: "[data-bank]" });
    expect(badge("SimpleFIN")).toHaveTextContent("Connected");
    expect(card("SimpleFIN").open).toBe(false);
    expect(within(card("SimpleFIN")).queryByText(/NO_ACCOUNTS/)).toBeNull();
    expect(screen.queryByText(/NO_ACCOUNTS/)).toBeNull();
    const amex = document.querySelector("details[data-connection='plaid:it3']") as HTMLElement;
    expect(within(amex).getByText("Plaid found no accounts at this bank that it can read")).toHaveClass("text-warning");
  });

  it("connects through Plaid as a bank or card, or as an investment account", async () => {
    serve(status());
    await renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "Connect a bank or card" }));
    await waitFor(() => expect(connectPlaid).toHaveBeenLastCalledWith("bank"));
    await userEvent.click(screen.getByRole("button", { name: "Connect an investment account" }));
    await waitFor(() => expect(connectPlaid).toHaveBeenLastCalledWith("investments"));
  });

  it("explains that Plaid needs API keys, with them open, when it isn't configured", async () => {
    serve(status([], { configured: false, client_id: "" }));
    await renderPage();
    const keys = (await screen.findByText("Plaid API keys · not set")).closest("details")!;
    expect(keys.open).toBe(true);
    expect(screen.getByText(/Plaid needs API keys first/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Connect a bank or card" })).toBeNull();
    keys.open = false;
    keys.dispatchEvent(new Event("toggle"));
    await userEvent.click(await screen.findByRole("button", { name: "Add them" }));
    await waitFor(() => expect(keys.open).toBe(true));
    expect(connectPlaid).not.toHaveBeenCalled();
  });

  it("keeps the Plaid API keys collapsed once they're set, with every field", async () => {
    serve(status([item()]));
    await renderPage();
    const summary = await screen.findByText("Plaid API keys · Keys saved · Production");
    const keys = summary.closest("details")!;
    expect(keys.open).toBe(false);
    expect(within(keys).getByLabelText("Client ID")).toHaveValue("cid");
    expect(within(keys).getByLabelText("Environment")).toHaveValue("production");
    const secret = within(keys).getByLabelText("Secret");
    expect(secret).toHaveAttribute("type", "password");
    expect(secret).toHaveAttribute("autocomplete", "new-password");
    expect(secret).toHaveAttribute("placeholder", "Key saved");
    await userEvent.click(within(keys).getByRole("button", { name: "Show Secret" }));
    expect(secret).toHaveAttribute("type", "text");
    await userEvent.click(within(keys).getByRole("button", { name: "Hide Secret" }));
    expect(secret).toHaveAttribute("type", "password");
  });

  it("redraws the page when the keys saved but the status can't be read again", async () => {
    let calls = 0;
    vi.mocked(api).mockImplementation((async (path: string) => {
      if (path === "/api/plaid/status") { if (++calls > 1) throw new Error("down"); return status([], { configured: false, client_id: "" }); }
      if (path === "/api/retail") throw new Error("The store imports' status didn't load");
      return {};
    }) as never);
    await renderPage();
    const keys = (await screen.findByText("Plaid API keys · not set")).closest("details")!;
    await userEvent.type(within(keys).getByLabelText("Client ID"), "abc");
    await userEvent.type(within(keys).getByLabelText("Secret"), "s3cret");
    await userEvent.click(within(keys).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(reload).toHaveBeenCalled());
  });

  it("saves Plaid's keys together with Save, not field by field, and empties the secret once saved", async () => {
    serve(status([], { configured: false, client_id: "" }));
    await renderPage();
    const keys = (await screen.findByText("Plaid API keys · not set")).closest("details")!;
    const save = within(keys).getByRole("button", { name: "Save" });
    expect(save).toBeDisabled();
    await userEvent.type(within(keys).getByLabelText("Client ID"), "abc");
    await userEvent.tab();
    expect(api).not.toHaveBeenCalledWith("/api/plaid/settings", expect.anything());
    await userEvent.click(save);
    expect(toast.error).toHaveBeenCalledWith("Enter the secret.");
    expect(api).not.toHaveBeenCalledWith("/api/plaid/settings", expect.anything());
    const secret = within(keys).getByLabelText("Secret");
    await userEvent.type(secret, "s3cret");
    await userEvent.selectOptions(within(keys).getByLabelText("Environment"), "sandbox");
    await userEvent.click(save);
    await waitFor(() => expect(api).toHaveBeenCalledWith("/api/plaid/settings",
      { method: "POST", body: { env: "sandbox", client_id: "abc", secret: "s3cret" } }));
    await waitFor(() => expect(secret).toHaveValue(""));
    // The status is read again and swapped in where it is; the keys' fields are the same elements, not a redrawn tab.
    await waitFor(() => expect(vi.mocked(api).mock.calls.filter((c) => c[0] === "/api/plaid/status")).toHaveLength(2));
    expect(reload).not.toHaveBeenCalled();
    expect(within(keys).getByLabelText("Secret")).toBe(secret);
    expect(keys.isConnected).toBe(true);
  });

  it("keeps the saved keys when Connect a bank is closed and opened again", async () => {
    let calls = 0;
    vi.mocked(api).mockImplementation((async (path: string) => {
      if (path === "/api/plaid/status") return ++calls === 1 ? status([], { configured: false, client_id: "" }) : status([]);
      if (path === "/api/retail") throw new Error("The store imports' status didn't load");
      return {};
    }) as never);
    await renderPage();
    const keys = (await screen.findByText("Plaid API keys · not set")).closest("details")!;
    await userEvent.type(within(keys).getByLabelText("Client ID"), "abc");
    await userEvent.type(within(keys).getByLabelText("Secret"), "s3cret");
    await userEvent.click(within(keys).getByRole("button", { name: "Save" }));
    await screen.findByRole("button", { name: "Connect a bank or card" });
    const toggle = screen.getByRole("button", { name: "Connect a bank" });
    await userEvent.click(toggle);
    await userEvent.click(toggle);
    expect(await screen.findByRole("button", { name: "Connect a bank or card" })).toBeInTheDocument();
    expect(screen.queryByText(/Plaid needs API keys first/)).toBeNull();
  });

  it("keeps Plaid Link's session IDs behind Details", async () => {
    const { plaidSession } = await import("./plaid.svelte");
    plaidSession.last = { sid: "sess-123", request: "req-9", at: "Oct 1" };
    serve(status());
    await renderPage();
    const sid = await screen.findByText("sess-123");
    expect(sid.closest("details")).not.toHaveAttribute("open");
    expect(within(sid.closest("details")!).getByText("Details of the last Plaid Link attempt")).toBeInTheDocument();
    plaidSession.last = null;
  });
});

describe("Accounts › Connections, bank connections", () => {
  const row = (key: string) => document.querySelector(`details[data-connection='${key}']`) as HTMLDetailsElement;
  const pill = (key: string) => row(key).querySelector("summary [data-status]")!;

  it("tells two logins at the same bank apart by the accounts each one reads, with their last digits", async () => {
    state.connected = true;
    serve(status([
      item({ item_id: "a", institution_name: "Sample Bank", created_at: "2026-02-01 10:00:00", accounts: [{ id: "a1", name: "Checking", type: "depository", mask: "1111", account_id: "pl:a1" }] }),
      item({ item_id: "b", institution_name: "Sample Bank", created_at: "2026-05-01 10:00:00", error: "ITEM_LOGIN_REQUIRED", accounts: [{ id: "b1", name: "Visa", type: "credit", mask: "4092", account_id: "pl:b1" }] }),
    ]));
    await renderPage({ accounts: [{ ...acct("pl:a1", null, "plaid"), name: "Joint Checking" }, { ...acct("pl:b1", null, "plaid"), name: "Cash Visa", kind: "credit" }] });
    await waitFor(() => expect(row("plaid:a")).not.toBeNull());
    expect(within(row("plaid:a").querySelector("summary")!).getByText("Joint Checking ··1111")).toBeInTheDocument();
    expect(within(row("plaid:b").querySelector("summary")!).getByText("Cash Visa ··4092")).toBeInTheDocument();
    expect(pill("plaid:a")).toHaveTextContent("Synced");
    expect(pill("plaid:a")).toHaveClass("text-good");
    expect(pill("plaid:b")).toHaveTextContent("Reconnect");
    expect(pill("plaid:b")).toHaveClass("text-warning");
    // Opened, each says it's Plaid's and when it was made (with the time, as there's a twin), then its accounts in full.
    expect(within(row("plaid:b")).getByText(/^Plaid · connected May 1,/)).toBeInTheDocument();
    expect(within(row("plaid:b")).getByRole("group", { name: "Sample Bank accounts" })).toHaveTextContent("Cash Visa");
  });

  it("gives each SimpleFIN bank a row, with SimpleFIN's message about that bank on it and its bridge and setup token inside", async () => {
    state.connected = true; state.simplefin = true; state.last_log = { at: "2026-09-30T14:00:00+00:00", ok: true, message: "2 new" };
    state.simplefin_warnings = ["Ally Bank: log in again", "The bridge is slow today"];
    serve(status());
    await renderPage({ accounts: [acct("sf1", "Discover"), acct("sf2", "Ally Bank")] });
    expect(pill("simplefin:Discover")).toHaveTextContent("Synced");
    expect(pill("simplefin:Ally Bank")).toHaveTextContent("Needs attention");
    expect(within(row("simplefin:Ally Bank")).getByText("Ally Bank: log in again")).toHaveClass("text-warning");
    expect(within(row("simplefin:Discover")).queryByText("Ally Bank: log in again")).toBeNull();
    expect(screen.getByText("SimpleFIN: The bridge is slow today")).toHaveClass("text-warning");
    expect(within(row("simplefin:Discover")).getByRole("link", { name: "SimpleFIN Bridge" })).toHaveAttribute("href", "https://beta-bridge.simplefin.org");
    await userEvent.click(within(row("simplefin:Discover")).getByRole("button", { name: "Replace the setup token" }));
    expect(within(row("simplefin:Discover")).getByLabelText("SimpleFIN setup token")).toBeInTheDocument();
  });

  it("opens the connection an account link points at (#accounts/connections?account=<id>), and only that one", async () => {
    const { accountFocus } = await import("./accountFocus.svelte");
    state.connected = true; state.simplefin = true;
    serve(status());
    accountFocus.id = "sf2";
    await renderPage({ accounts: [acct("sf1", "Discover"), acct("sf2", "Ally Bank")] });
    expect(row("simplefin:Ally Bank").open).toBe(true);
    expect(row("simplefin:Discover").open).toBe(false);
    await waitFor(() => expect(accountFocus.id).toBe(""));
    expect(row("simplefin:Ally Bank").open).toBe(true);
  });

  it("opens only the failing Plaid connection's row from an account's Reconnect (#accounts/connections?item=<item id>)", async () => {
    const { accountFocus } = await import("./accountFocus.svelte");
    state.connected = true;
    serve(status([item({ item_id: "a", institution_name: "Sample Bank", accounts: [{ id: "a1", name: "Checking", type: "depository", account_id: "pl:a1" }] }),
      item({ item_id: "b", institution_name: "Other Bank", accounts: [{ id: "b1", name: "Savings", type: "depository", account_id: "pl:b1" }] })]));
    accountFocus.item = "a";
    await renderPage({ accounts: [acct("pl:a1", null, "plaid"), acct("pl:b1", null, "plaid")] });
    await waitFor(() => expect(row("plaid:a")).not.toBeNull());
    expect(row("plaid:a").open).toBe(true);
    expect(row("plaid:b").open).toBe(false);
    await waitFor(() => expect(accountFocus.item).toBe(""));
    const inner = [...row("plaid:a").querySelectorAll("details")];
    expect(inner.length).toBeGreaterThan(0);
    expect(inner.every((d) => !d.open)).toBe(true);   // the account's own row stays shut
  });

  it("opens the Plaid connection from Reconnect for a card it brings only statements for, not the SimpleFIN row that has the card", async () => {
    const { accountFocus } = await import("./accountFocus.svelte");
    state.connected = true; state.simplefin = true;
    serve(status([item({ item_id: "a", institution_name: "Sample Bank", error: "ITEM_LOGIN_REQUIRED",
      accounts: [{ id: "a1", name: "Rewards Card", type: "credit", account_id: "sf1" }] })]));
    accountFocus.item = "a";
    await renderPage({ accounts: [acct("sf1", "Sample Bank")] });
    await waitFor(() => expect(row("plaid:a")).not.toBeNull());
    expect(row("plaid:a").open).toBe(true);
    expect(row("simplefin:Sample Bank").open).toBe(false);
    expect(within(row("plaid:a")).getByRole("button", { name: "Reconnect" })).toBeInTheDocument();
    // The card is named once, on the SimpleFIN row its transactions come from; the Plaid row counts it.
    expect(within(row("plaid:a").querySelector("summary")!).getByText("Statements for 1 account")).toBeInTheDocument();
    expect(row("plaid:a")).not.toHaveTextContent("sf1");
    expect(within(row("simplefin:Sample Bank").querySelector("summary")!).getByText("sf1 · statements from Plaid")).toBeInTheDocument();
  });

  it("tells two logins at one bank apart by when each was made when both bring only statements for cards SimpleFIN's row names", async () => {
    state.connected = true; state.simplefin = true;
    serve(status([
      item({ item_id: "a", institution_name: "Sample Bank", created_at: "2026-02-01 15:00:00", accounts: [{ id: "a1", name: "Visa", type: "credit", mask: "4092", account_id: "sf1" }] }),
      item({ item_id: "b", institution_name: "Sample Bank", created_at: "2026-05-01 15:00:00", accounts: [{ id: "b1", name: "Mastercard", type: "credit", mask: "7731", account_id: "sf2" }] }),
    ]));
    await renderPage({ accounts: [acct("sf1", "Sample Bank"), acct("sf2", "Sample Bank")] });
    await waitFor(() => expect(row("plaid:a")).not.toBeNull());
    expect(row("plaid:a").querySelector("summary")).toHaveTextContent(/Statements for 1 account · connected Feb 1, \d+:00 [AP]M/);
    expect(row("plaid:b").querySelector("summary")).toHaveTextContent(/Statements for 1 account · connected May 1, \d+:00 [AP]M/);
    expect(within(row("simplefin:Sample Bank").querySelector("summary")!).getByText("sf1 · sf2 · statements from Plaid")).toBeInTheDocument();
    expect(within(row("simplefin:Sample Bank")).getByText("Statements for these accounts come from Plaid.")).toBeInTheDocument();
  });

  it("shows only when it was connected, not No accounts yet, for a second login at a bank that names none of its accounts", async () => {
    state.connected = true;
    serve(status([
      item({ item_id: "a", institution_name: "Sample Bank", created_at: "2026-02-01 15:00:00", accounts: [{ id: "a1", name: "Checking", type: "depository", mask: "1111", account_id: "pl:a1" }] }),
      item({ item_id: "b", institution_name: "Sample Bank", created_at: "2026-05-01 15:00:00", accounts: [{ id: "b1", name: "Checking", type: "depository", mask: "1111", account_id: "pl:a1" }] }),
    ]));
    await renderPage({ accounts: [{ ...acct("pl:a1", null, "plaid"), name: "Joint Checking" }] });
    await waitFor(() => expect(row("plaid:b")).not.toBeNull());
    expect(row("plaid:b").querySelector("summary")).toHaveTextContent(/connected May 1, \d+:00 [AP]M/);
    expect(row("plaid:b").querySelector("summary")).not.toHaveTextContent("No accounts yet");
  });

  it("treats two logins whose bank names differ only by case or surrounding spaces as the same bank for that line", async () => {
    state.connected = true;
    serve(status([
      item({ item_id: "a", institution_name: "Sample Bank", created_at: "2026-02-01 15:00:00", accounts: [{ id: "a1", name: "Checking", type: "depository", mask: "1111", account_id: "pl:a1" }] }),
      item({ item_id: "b", institution_name: " SAMPLE bank ", created_at: "2026-05-01 15:00:00", accounts: [{ id: "b1", name: "Checking", type: "depository", mask: "1111", account_id: "pl:a1" }] }),
    ]));
    await renderPage({ accounts: [{ ...acct("pl:a1", null, "plaid"), name: "Joint Checking" }] });
    await waitFor(() => expect(row("plaid:b")).not.toBeNull());
    expect(row("plaid:b").querySelector("summary")).toHaveTextContent(/connected May 1, \d+:00 [AP]M/);
    expect(row("plaid:b").querySelector("summary")).not.toHaveTextContent("No accounts yet");
  });

  it("names a card with Plaid's statements and SimpleFIN's transactions once, on its SimpleFIN row, with where its statements come from", async () => {
    state.connected = true; state.simplefin = true;
    serve(status([item({ item_id: "a", institution_name: "Sample Bank", created_at: "2026-02-01 10:00:00",
      accounts: [{ id: "a1", name: "Checking", type: "depository", mask: "1111", account_id: "pl:a1" },
        { id: "a2", name: "Card", type: "credit", mask: "4092", account_id: "sf-card" }] })]));
    await renderPage({ accounts: [{ ...acct("pl:a1", null, "plaid"), name: "Joint Checking" },
      { ...acct("sf-card", "Sample Bank"), name: "Example Card", kind: "credit" }] });
    await waitFor(() => expect(row("plaid:a")).not.toBeNull());
    const summaries = [...document.querySelectorAll("details[data-connection] > summary")].map((s) => s.textContent ?? "");
    expect(summaries.filter((t) => t.includes("Example Card"))).toHaveLength(1);
    expect(within(row("simplefin:Sample Bank").querySelector("summary")!).getByText("Example Card · statements from Plaid")).toBeInTheDocument();
    expect(within(row("plaid:a").querySelector("summary")!).getByText("Joint Checking ··1111 · Statements for 1 more account")).toBeInTheDocument();
    expect(within(within(row("plaid:a")).getByRole("group", { name: "Sample Bank accounts" })).queryByText("Example Card")).toBeNull();
    expect(within(within(row("simplefin:Sample Bank")).getByRole("group", { name: "Sample Bank accounts" })).getByText("Example Card")).toBeInTheDocument();
    expect(within(row("plaid:a")).getByText("Brings in the statements of 1 account whose transactions come through SimpleFIN.")).toBeInTheDocument();
  });

  it("keeps a link to a Plaid account until Plaid's connections have loaded, then opens its connection", async () => {
    const { accountFocus } = await import("./accountFocus.svelte");
    state.connected = true;
    let answer: (s: PlaidStatus) => void = () => {};
    vi.mocked(api).mockImplementation((async (path: string) => {
      if (path === "/api/plaid/status") return new Promise((res) => { answer = res; });
      return [];
    }) as never);
    accountFocus.id = "pl:a1";
    render(AccountsSection, { accounts: [{ ...acct("pl:a1", null, "plaid"), name: "Joint Checking" }] });
    expect(screen.getByText("Loading…")).toBeInTheDocument();
    expect(screen.queryByText("Joint Checking")).toBeNull();
    expect(accountFocus.id).toBe("pl:a1");
    answer(status([item({ item_id: "a", institution_name: "Sample Bank", accounts: [{ id: "a1", name: "Checking", type: "depository", account_id: "pl:a1" }] })]));
    await waitFor(() => expect(row("plaid:a")).not.toBeNull());
    expect(row("plaid:a").open).toBe(true);
    await waitFor(() => expect(accountFocus.id).toBe(""));
    expect(screen.queryByText("Other accounts")).toBeNull();
  });

  it("holds New from Plaid back until your accounts are known, so it never offers only adding new ones", async () => {
    state.connected = true;
    serve(status([item({ item_id: "a", institution_name: "Sample Bank", accounts: [{ id: "a1", name: "Checking", type: "depository", account_id: null }] })]));
    let fail: (e: Error) => void = () => {};
    render(AccountsSection, { load: () => new Promise((_res, rej) => { fail = rej; }) });
    await waitFor(() => expect(vi.mocked(api)).toHaveBeenCalledWith("/api/plaid/status"));
    await Promise.resolve();
    expect(screen.queryByText("New from Plaid")).toBeNull();
    fail(new Error("accounts down"));
    expect(await screen.findByText(/Your accounts didn’t load/)).toBeInTheDocument();
    expect(screen.queryByText("New from Plaid")).toBeNull();
    expect(screen.queryByRole("combobox")).toBeNull();
  });

  it("says when Plaid's connections didn't load, and lists Plaid's accounts without claiming no connection brings them in", async () => {
    state.connected = true;
    serve(new Error("Plaid is down"));
    render(AccountsSection, { accounts: [{ ...acct("pl:a1", null, "plaid"), name: "Joint Checking" }] });
    expect(await screen.findByText("Plaid’s connections didn’t load. Reload the page to try again.")).toHaveClass("text-warning");
    expect(screen.getByText("Joint Checking")).toBeInTheDocument();
    expect(screen.getByText("Plaid’s connections didn’t load, so the accounts Plaid brings in are listed here for now.")).toBeInTheDocument();
    expect(screen.queryByText("Not brought in by any of the connections above.")).toBeNull();
    expect(screen.getByRole("button", { name: "Connect a bank" })).toBeInTheDocument();
  });

  it("starts with the ways to connect a bank open until one is connected, then folds them under Connect a bank", async () => {
    serve(status());
    const { unmount } = render(AccountsSection, { accounts: [] });
    expect(screen.getByRole("button", { name: "Connect a bank" })).toHaveAttribute("aria-expanded", "true");
    unmount();
    state.connected = true;
    render(AccountsSection, { accounts: [] });
    expect(screen.getByRole("button", { name: "Connect a bank" })).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("group", { name: "Ways to connect a bank" })).toBeNull();
  });
});

describe("Settings → Services, the optional services", () => {
  it("are collapsed, and say On or Not set for each", async () => {
    state.connected = true; state.ai_configured = true; state.finnhub_configured = true;
    serve(status());
    await renderPage();
    for (const name of ["AI categorization", "Email receipts", "Home values", "Live stock prices", "Merchant and bank logos"]) {
      expect(card(name).open).toBe(false);
    }
    expect(badge("AI categorization")).toHaveTextContent("On");
    expect(badge("Live stock prices")).toHaveTextContent("On");
    expect(badge("Home values")).toHaveTextContent("Not set");
    expect(badge("Merchant and bank logos")).toHaveTextContent("Not set");
    expect(badge("Email receipts")).toHaveTextContent("Not set");
  });

  it("open to the key field, and never show a saved key", async () => {
    state.connected = true; state.realie_configured = true;
    serve(status());
    await renderPage();
    expect(badge("Home values")).toHaveTextContent("On");
    await userEvent.click(within(card("Home values")).getByText("Home values"));
    expect(card("Home values").open).toBe(true);
    const key = within(card("Home values")).getByLabelText("Realie API key");
    expect(key).toHaveAttribute("type", "password");
    expect(key).toHaveAttribute("autocomplete", "new-password");
    expect(key).toHaveValue("");
    expect(key).toHaveAttribute("placeholder", "Key saved");
  });

  it("empties each key field once its key is saved", async () => {
    state.connected = true;
    serve(status());
    await renderPage();
    for (const [row, label, path] of [["Home values", "Realie API key", "/api/realie/settings"], ["Live stock prices", "Finnhub API key", "/api/finnhub/settings"],
      ["Merchant and bank logos", "Publishable key", "/api/logodev/settings"]]) {
      const key = within(card(row)).getByLabelText(label);
      await userEvent.type(key, "k-123");
      await userEvent.tab();
      await waitFor(() => expect(api).toHaveBeenCalledWith(path, expect.objectContaining({ method: "POST" })));
      await waitFor(() => expect(key).toHaveValue(""));
    }
  });

  it("need attention when they hold an error, opening with it said plainly and the service's words under Details", async () => {
    state.connected = true; state.ai_configured = true; state.finnhub_configured = true; state.logodev_configured = true;
    state.last_llm_error = "401 Unauthorized from upstream";
    statuses = { "/api/finnhub/status": { configured: true, active: true, connected: false, symbols: 0, limit: 50, error: "socket closed 1006" },
      "/api/logodev/status": { plaid: 0, logodev: 2, unknown: 0, waiting: 0, last_error: "HTTP 403", last_error_name: null, searchable: false, fetching: false } };
    serve(status());
    await renderPage();
    for (const name of ["AI categorization", "Live stock prices", "Merchant and bank logos"]) {
      await waitFor(() => expect(badge(name)).toHaveTextContent("Needs attention"));
      expect(badge(name)).toHaveAttribute("data-status", "warn");
      expect(card(name).open).toBe(true);
    }
    expect(within(card("AI categorization")).getByText("The last AI request failed.")).toBeInTheDocument();
    expect(within(card("AI categorization")).getByText("401 Unauthorized from upstream").closest("details")).not.toHaveAttribute("open");
    expect(within(card("Live stock prices")).getByText("socket closed 1006").closest("details")).toBeTruthy();
    expect(within(card("Merchant and bank logos")).getByText(/By website: HTTP 403/).closest("details")).toBeTruthy();
    expect(badge("Home values")).toHaveTextContent("Not set");
  });

  it("shows the store imports' row needing attention when Carta's last read went wrong", async () => {
    state.connected = true;
    const store = { name: "Store", orders: 0, read: 0, matched: 0, unmatched: 0 };
    statuses = { "/api/equity": { carta: { env: "production", has_secret: false, connected: false, web_error: "Carta changed its page" } },
      "/api/retail": { ai: false, stores: { amazon: store, target: store, costco: store }, recent: [] } };
    serve(status());
    await renderPage();
    await waitFor(() => expect(badge("Store imports")).toHaveTextContent("Needs attention"));
    expect(card("Store imports").open).toBe(true);
    expect(within(card("Store imports")).getByText("Runway for iPhone couldn’t read Carta last time.")).toBeInTheDocument();
    expect(within(card("Store imports")).getByText("Carta changed its page").closest("details")).not.toHaveAttribute("open");
  });

  it("ask only your Ollama server: no provider menu, key or web search, just its address and model", async () => {
    state.connected = true;
    Object.assign(state, { ollama_url: "", ollama_model: "llama3.1", ollama_model_default: "llama3.1" });
    serve(status());
    await renderPage();
    expect(within(card("AI categorization").querySelector("summary")!).getByText("Ollama · sorts new transactions into categories")).toBeInTheDocument();
    const ai = within(card("AI categorization"));
    expect(ai.queryByLabelText("Provider")).toBeNull();
    expect(ai.queryByRole("combobox")).toBeNull();
    expect(ai.queryByLabelText(/API key/)).toBeNull();
    expect(ai.queryByRole("button", { name: "Remove key" })).toBeNull();
    expect(ai.queryByText(/Search the web/)).toBeNull();
    expect(ai.getAllByRole("textbox").map((e) => e.closest("label")!.textContent!.trim())).toEqual(["Ollama address", "Model"]);
    expect(ai.getByRole("checkbox", { name: /Categorize new merchants during each sync/ })).toBeInTheDocument();
    await userEvent.type(ai.getByLabelText("Ollama address"), "http://localhost:11434");
    await userEvent.tab();
    await waitFor(() => expect(api).toHaveBeenCalledWith("/api/settings", { method: "POST", body: { ollama_url: "http://localhost:11434" } }));
  });

  it("say what the AI is sent, link to Ollama, and show the default model as its placeholder", async () => {
    state.connected = true; state.ai_configured = true;
    Object.assign(state, { ollama_url: "http://localhost:11434", ollama_model: "qwen2.5", ollama_model_default: "llama3.1" });
    serve(status());
    await renderPage();
    const ai = within(card("AI categorization"));
    expect(ai.getByText(/never account names or numbers/)).toBeInTheDocument();
    expect(ai.getByRole("link", { name: "Ollama" })).toHaveAttribute("href", "https://ollama.com");
    expect(ai.getByLabelText("Ollama address")).toHaveValue("http://localhost:11434");
    const model = ai.getByLabelText("Model");
    expect(model).toHaveValue("qwen2.5");
    expect(model).toHaveAttribute("placeholder", "llama3.1");
    await userEvent.clear(model);
    await userEvent.tab();
    await waitFor(() => expect(api).toHaveBeenCalledWith("/api/settings", { method: "POST", body: { ollama_model: "" } }));
  });

  it("puts an AI switch back when saving it fails", async () => {
    serve(status());
    vi.mocked(api).mockImplementation(async (path: string) => {
      if (path === "/api/settings") throw new Error("Couldn’t save");
      if (path === "/api/plaid/status") return status();
      if (path === "/api/retail") throw new Error("no");
      return {};
    });
    state.auto_ai_on_sync = true;
    await renderPage();
    const box = within(card("AI categorization")).getByLabelText(/Categorize new merchants during each sync/);
    expect(box).toBeChecked();
    await userEvent.click(box);
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Couldn’t save"));
    expect(box).toBeChecked();
  });
});

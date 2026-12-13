// @vitest-environment jsdom
// Settings → Accounts → Stores (the iPhone app only): each store's state, the buttons' calls over the bridge, the
// shell's change events, and the store imports' card (what Runway has) staying as it is outside the app.
import { render, screen, waitFor, within } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", async (orig) => ({ ...(await orig()), api: vi.fn() }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));
vi.mock("$lib/app.svelte", () => ({ app: { state: {}, version: 0 }, refreshState: vi.fn() }));

import { api } from "$lib/api";
import { STORES_EVENT, type StoresStatus, type StoreStatus } from "$lib/storesBridge";
import StoreImportsSection from "./StoreImportsSection.svelte";
import StoresCard from "./StoresCard.svelte";

const iso = (msAgo: number) => new Date(Date.now() - msAgo).toISOString();
const st = (id: string, name: string, state: string, extra: object = {}) => ({ id, name, state, progress: null, last: null, ...extra }) as StoreStatus;
function status(over: Partial<StoresStatus> = {}): StoresStatus {
  return {
    running: null, cartaEvery: 7,
    stores: [
      st("amazon", "Amazon", "signedIn", { last: { ok: true, at: iso(2 * 3600e3), message: "38 orders · 4 newly matched" } }),
      st("target", "Target", "needsSignIn", { last: { ok: false, at: iso(3600e3), message: "Target asked for a new sign-in" } }),
      st("costco", "Costco", "signedIn"),
      st("carta", "Carta", "notSetUp"),
    ],
    ...over,
  } as StoresStatus;
}

let post: ReturnType<typeof vi.fn>;
function bridge(first: StoresStatus) {
  post = vi.fn(async () => first);
  (window as unknown as { webkit: unknown }).webkit = { messageHandlers: { runwayStores: { postMessage: post } } };
}
const row = (id: string) => document.querySelector<HTMLElement>(`[data-store=${id}]`)!;
const sent = () => post.mock.calls.map((c) => c[0]);

beforeEach(() => { vi.mocked(api).mockReset(); });
afterEach(() => { delete (window as unknown as { webkit?: unknown }).webkit; });

describe("Stores card", () => {
  it("shows each state", async () => {
    bridge(status({ running: "carta", stores: [
      st("amazon", "Amazon", "signedIn", { last: { ok: true, at: iso(2 * 3600e3), message: "38 orders · 4 newly matched" } }),
      st("target", "Target", "needsSignIn"),
      st("costco", "Costco", "importing", { progress: "Reading Costco receipts, 2 of 6…" }),
      st("carta", "Carta", "notSetUp"),
    ] }));
    render(StoresCard);
    await screen.findByText("Reading Costco receipts, 2 of 6…");
    expect(row("amazon").textContent).toMatch(/Last imported 2 hours ago: 38 orders · 4 newly matched/);
    expect(within(row("amazon")).getByRole("button", { name: "Import now" })).toBeDisabled();   // something is running
    expect(row("target").textContent).toContain("Needs sign-in");
    expect(within(row("target")).getByRole("button", { name: "Sign in" })).toBeInTheDocument();
    expect(within(row("target")).getByRole("button", { name: "Sign out" })).toBeInTheDocument();
    expect(row("carta").textContent).toContain("Not set up");
    expect(within(row("carta")).queryByRole("button", { name: "Sign out" })).toBeNull();
    expect(screen.getByLabelText("Read Carta")).toHaveValue("7");
  });

  it("shows why a sign-in didn't open for a store not set up", async () => {
    // Signing out left the store's data on the phone (WebKit refused to delete it yet): the sheet doesn't open on it.
    const refused = status({ stores: [
      st("amazon", "Amazon", "notSetUp", { last: { ok: false, at: iso(10e3), message: "Couldn't finish signing out of Amazon on this phone yet. Try again in a moment." } }),
      st("target", "Target", "notSetUp"), st("costco", "Costco", "notSetUp"), st("carta", "Carta", "notSetUp"),
    ] });
    bridge(status({ stores: [st("amazon", "Amazon", "notSetUp"), st("target", "Target", "notSetUp"), st("costco", "Costco", "notSetUp"), st("carta", "Carta", "notSetUp")] }));
    render(StoresCard);
    await waitFor(() => expect(row("amazon")).not.toBeNull());
    const button = within(row("amazon")).getByRole("button", { name: "Sign in" });
    post.mockResolvedValueOnce(refused);
    await userEvent.click(button);
    await waitFor(() => expect(row("amazon").textContent).toContain("Couldn't finish signing out of Amazon on this phone yet. Try again in a moment."));
    expect(row("amazon").textContent).toContain("Not set up");
    expect(sent()).toContainEqual({ op: "signIn", store: "amazon" });
  });

  it("says a signed-in store has nothing yet, and shows a failed import as an error", async () => {
    bridge(status({ stores: [
      st("amazon", "Amazon", "signedIn"),
      st("target", "Target", "signedIn", { last: { ok: false, at: iso(5 * 60e3), message: "Couldn't read the order list" } }),
      st("costco", "Costco", "importing"),
      st("carta", "Carta", "notSetUp"),
    ] }));
    render(StoresCard);
    await screen.findByText("Signed in, not imported yet");
    expect(screen.getByText("Couldn't read the order list")).toHaveClass("text-destructive");
    expect(row("target").textContent).toContain("(5 minutes ago)");
    expect(row("costco").textContent).toContain("Importing…");
  });

  it("calls the bridge for each button", async () => {
    bridge(status());
    render(StoresCard);
    await screen.findByText(/38 orders/);
    const user = userEvent.setup();
    await user.click(within(row("target")).getByRole("button", { name: "Sign in" }));
    await user.click(within(row("carta")).getByRole("button", { name: "Sign in" }));
    await user.click(within(row("amazon")).getByRole("button", { name: "Import now" }));
    await user.selectOptions(screen.getByLabelText("Read Carta"), "30");
    expect(sent()).toEqual([{ op: "status" }, { op: "signIn", store: "target" }, { op: "signIn", store: "carta" },
      { op: "import", store: "amazon" }, { op: "setCartaEvery", days: 30 }]);
  });

  it("asks before signing out", async () => {
    bridge(status());
    render(StoresCard);
    await screen.findByText(/38 orders/);
    const user = userEvent.setup();
    await user.click(within(row("amazon")).getByRole("button", { name: /Sign out/ }));
    expect(sent()).toEqual([{ op: "status" }]);
    await user.click(await screen.findByRole("button", { name: "Sign out of Amazon on this phone?" }));
    expect(sent().at(-1)).toEqual({ op: "signOut", store: "amazon" });
  });

  it("follows the app's events", async () => {
    bridge(status());
    render(StoresCard);
    await screen.findByText(/38 orders/);
    window.dispatchEvent(new CustomEvent(STORES_EVENT, { detail: status({ running: "costco", stores: [
      st("amazon", "Amazon", "signedIn"), st("target", "Target", "signedIn"),
      st("costco", "Costco", "importing", { progress: "Reading Costco receipts, 3 of 6…" }), st("carta", "Carta", "notSetUp"),
    ] }) }));
    await screen.findByText("Reading Costco receipts, 3 of 6…");
    window.dispatchEvent(new CustomEvent(STORES_EVENT, { detail: { garbage: 1 } }));
    expect(screen.getByText("Reading Costco receipts, 3 of 6…")).toBeInTheDocument();
  });

  it("shows a refusal inline", async () => {
    bridge(status());
    render(StoresCard);
    await screen.findByText(/38 orders/);
    post.mockRejectedValueOnce(new Error("Sign-in was cancelled"));
    await userEvent.setup().click(within(row("target")).getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Sign-in was cancelled");
  });
});

describe("Settings' store imports section", () => {
  const store = { name: "Amazon", orders: 0, matched: 0, unmatched: 0, last: null };
  const retail = { ai: false, recent: [],
    stores: { amazon: store, target: { ...store, name: "Target" }, costco: { ...store, name: "Costco" } } };
  beforeEach(() => { vi.mocked(api).mockImplementation((async (path: string) => (path === "/api/retail" ? retail : new Promise(() => {}))) as never); });

  it("has no Stores card outside the app, and the store imports' card as before", async () => {
    render(StoreImportsSection);
    expect(await screen.findByText("Store imports")).toBeInTheDocument();
    expect(screen.queryByText("Stores")).toBeNull();
  });

  it("shows the row On when only Carta has been read", async () => {
    vi.mocked(api).mockImplementation((async (path: string) => (path === "/api/retail" ? retail
      : path === "/api/equity" ? { carta: { web_last: "2026-06-14", web_via: "app" } } : new Promise(() => {}))) as never);
    render(StoreImportsSection);
    await screen.findByText("Store imports");
    await waitFor(() => expect(document.querySelector("summary [data-status]")).toHaveTextContent("On"));
  });

  it("puts the Stores card before the store imports' inside the app", async () => {
    bridge(status());
    render(StoreImportsSection);
    const stores = await screen.findByText("Stores");
    const imports = await screen.findByText("Store imports");
    expect(stores.compareDocumentPosition(imports) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    await waitFor(() => expect(post).toHaveBeenCalled());
  });
});

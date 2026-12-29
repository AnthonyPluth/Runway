// @vitest-environment jsdom
import { render, screen } from "@testing-library/svelte";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", () => ({ api: vi.fn(), newPage: vi.fn(), session: {} }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));
vi.mock("$lib/categories.svelte", () => ({ loadCategories: vi.fn(async () => []), categories: { list: [] }, catLabel: (x: string) => x,
  catLook: () => ({ color: "#888" }), categoryGroups: () => [], catParentOf: () => null }));

import { api } from "$lib/api";
import { app } from "$lib/app.svelte";
import Settings from "./Settings.svelte";

const serve = (fail: string[] = [], hold: string[] = []) => vi.mocked(api).mockImplementation((async (path: string) => {
  if (hold.includes(path)) return new Promise(() => {});
  if (fail.includes(path)) throw new Error(`${path} broke`);
  if (path === "/api/accounts") return [{ id: "chk", name: "Checking", kind: "checking", balance: 100 }];
  if (path === "/api/rules" || path === "/api/accounts/deleted") return [];
  if (path === "/api/plaid/status") return { configured: false, env: "production", items: [] };
  if (path === "/api/settings/keys") return { copies: 0, different: 0, only_here: [], failing: { realie: null, finnhub: null, logodev: null, logodev_name: null } };
  if (path === "/api/mailboxes") return { configured: false, mailboxes: [] };
  if (path === "/api/storelookup") return { on: false, ready: false, missing: ["MAPKIT_TEAM_ID"], problems: [] };
  if (path === "/api/mcp-settings") return { connections: [], keys: [], allow_writes: false, allow_categorize: false, allow_all: false };
  if (path === "/api/retail") throw new Error("not in this test");
  return {};
}) as never);

beforeEach(() => { vi.mocked(api).mockReset(); app.state = { connected: true, brands: {} } as never; });

describe("Settings, tab by tab", () => {
  it("still shows Services and Data when the rules don't load", async () => {
    serve(["/api/rules"]);
    const { unmount } = render(Settings, { sub: "services" });
    expect(await screen.findByRole("heading", { name: "Optional" })).toBeInTheDocument();
    expect(screen.queryByText(/didn’t load/)).toBeNull();
    unmount();
    render(Settings, { sub: "advanced" });
    expect(await screen.findAllByText(/Backup/)).not.toHaveLength(0);
    expect(screen.queryByText(/didn’t load/)).toBeNull();
  });

  it("says so on the Rules tab, with a way to try again", async () => {
    serve(["/api/rules"]);
    render(Settings, { sub: "rules" });
    expect(await screen.findByText("This tab didn’t load. The others still work.")).toBeInTheDocument();
    expect(screen.getByText("/api/rules broke")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("has no Accounts tab and no bank connections (they're in Accounts › Connections), and lists Services first", async () => {
    serve();
    render(Settings, { sub: "categories" });
    const tabs = screen.getAllByRole("link").map((l) => l.textContent?.trim());
    expect(tabs.slice(0, 5)).toEqual(["Services", "Categories", "Rules", "Notifications", "Data"]);
    expect(screen.getByRole("link", { name: "Categories" })).toHaveAttribute("aria-current", "page");
    expect(screen.queryByRole("link", { name: "Accounts" })).toBeNull();
    expect(screen.queryByText("Bank connections")).toBeNull();
    expect(screen.queryByRole("button", { name: "Connect a bank" })).toBeNull();
  });

  it("opens Services, with the optional services and no bank connections, from an old Extension link", async () => {
    serve();
    render(Settings, { sub: "extension" });
    expect(await screen.findByRole("heading", { name: "Optional" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Services" })).toHaveAttribute("aria-current", "page");
    expect(screen.queryByText("Bank connections")).toBeNull();
    expect(screen.queryByRole("button", { name: "Connect a bank" })).toBeNull();
  });
});

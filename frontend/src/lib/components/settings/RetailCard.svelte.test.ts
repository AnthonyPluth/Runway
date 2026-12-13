// @vitest-environment jsdom
import { render, screen } from "@testing-library/svelte";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", async (orig) => ({ ...(await orig()), api: vi.fn() }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));
vi.mock("$lib/app.svelte", () => ({ app: { state: {}, version: 0 }, refreshState: vi.fn() }));

import { api } from "$lib/api";
import RetailCard from "./RetailCard.svelte";

const store = { name: "Amazon", orders: 0, matched: 0, unmatched: 0, last: null };
const retail = (over: object = {}) => ({ ai: false, recent: [],
  stores: { amazon: store, target: { ...store, name: "Target" }, costco: { ...store, name: "Costco" } }, ...over });
const pill = () => document.querySelector("summary [data-status]")!;

beforeEach(() => { vi.mocked(api).mockReset(); });

describe("the store imports' row", () => {
  it("points at Runway for iPhone, with no key, download or install steps", async () => {
    vi.mocked(api).mockResolvedValue(retail() as never);
    render(RetailCard);
    expect(await screen.findByText("Store imports")).toBeInTheDocument();
    expect(screen.getByText("Amazon, Target, Costco and Carta, read by Runway for iPhone")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "How to set it up" })).toHaveAttribute("href", "https://anthonypluth.github.io/Runway/start/ios/");
    expect(screen.queryByText(/Install steps|Key made|extension/i)).toBeNull();
    expect(screen.queryByRole("button", { name: /key/i })).toBeNull();
    expect(document.querySelector("a[href*='extension.zip']")).toBeNull();
    expect(vi.mocked(api).mock.calls.map(([path]) => path)).toEqual(["/api/retail"]);
  });

  it("is Not set until a store has been imported, then On", async () => {
    vi.mocked(api).mockResolvedValue(retail() as never);
    const { unmount } = render(RetailCard);
    await screen.findByText("Store imports");
    expect(pill()).toHaveTextContent("Not set");
    unmount();
    vi.mocked(api).mockResolvedValue(retail({ stores: { amazon: { ...store, orders: 1 }, target: { ...store, name: "Target" },
      costco: { ...store, name: "Costco" } } }) as never);
    render(RetailCard);
    await screen.findByText(/^1 order /);
    expect(pill()).toHaveTextContent("On");
  });

  it("is On when only Carta has been read", async () => {
    vi.mocked(api).mockResolvedValue(retail() as never);
    render(RetailCard, { carta: true });
    await screen.findByText("Store imports");
    expect(pill()).toHaveTextContent("On");
  });

  it("needs attention when Carta's last read went wrong", async () => {
    vi.mocked(api).mockResolvedValue(retail() as never);
    render(RetailCard, { problem: true });
    await screen.findByText("Store imports");
    expect(pill()).toHaveTextContent("Needs attention");
  });
});

describe("each store's line", () => {
  it("says when Runway for iPhone did the last import, and not for one from before it", async () => {
    const last = new Date(Date.now() - 2 * 3600 * 1000).toISOString();
    vi.mocked(api).mockResolvedValue(retail({ stores: {
      amazon: { ...store, orders: 2, last, via: "app" }, target: { ...store, name: "Target", orders: 1, last, via: null },
      costco: { ...store, name: "Costco" } } }) as never);
    render(RetailCard);
    expect((await screen.findByText(/^2 orders/)).textContent).toMatch(/· imported 2 hours ago with Runway for iPhone\s*$/);
    expect(screen.getByText(/^1 order /).textContent).toMatch(/· imported 2 hours ago\s*$/);
    expect(screen.getByText("not imported yet")).toBeInTheDocument();
  });
});

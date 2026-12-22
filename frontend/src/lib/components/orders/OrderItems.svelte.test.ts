// @vitest-environment jsdom
import { render, screen, waitFor, within } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", () => ({ api: vi.fn(), newPage: vi.fn() }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));

import { api } from "$lib/api";
import { toast } from "svelte-sonner";
import { categories } from "$lib/categories.svelte";
import { category } from "../../../test/fixtures";
import OrderDetail from "./OrderDetail.svelte";

const item = (id: number, title: string, amount: number, cat: string | null, quantity = 1) => ({ id, title, amount, quantity, category: cat });
const items = [item(1, "SPARKLING WTR 35/12OZ T9H6P120", 14.99, "Beverages"), item(2, "OLIVE OIL 2L P210 SL365", 18.49, "Pantry"),
  item(3, "PASTA VRTY 6/500G T8H7P96", 10.99, "Pantry"), item(4, "COLD BREW 6/11OZ SL120 P80", 27.98, "Beverages", 2),
  item(5, "SHELF BIN SET 3PC T12H4 P48", 24.99, null)];
const order = (extra: object = {}) => ({ id: "x", retailer: "costco", channel: "store", order_number: "210000000000000000000017", placed: "2026-09-26",
  total: 103.85, subtotal: 97.44, tax: 6.41, details: 1, url: "https://www.costco.com", charges: [], items, ...extra });
const serve = (o: unknown, reply: unknown = {}) => vi.mocked(api).mockImplementation((async (path: string, opts?: { method?: string }) =>
  (opts?.method === "POST" ? reply : o)) as never);
const rows = () => [...document.querySelectorAll<HTMLElement>("[data-order-category]")].map((e) => e.dataset.orderCategory);
const header = (name: string) => screen.getByRole("button", { name: new RegExp(`^${name}`) });

beforeEach(() => {
  categories.list = [category("Beverages"), category("Pantry"), category("Shopping")];
  vi.mocked(api).mockReset();
  vi.mocked(toast).mockClear();
});

describe("an order's items by category", () => {
  it("puts the items with no category first, then each category, largest total first, all closed", async () => {
    serve(order());
    render(OrderDetail, { orderId: "x" });
    const needs = await screen.findByText("1 item needs a category");
    expect(rows()).toEqual(["Beverages", "Pantry"]);
    expect(needs.compareDocumentPosition(header("Beverages")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByText("Shelf Bin Set 3pc")).toHaveAttribute("title", "SHELF BIN SET 3PC T12H4 P48");
    expect(screen.getByRole("combobox", { name: "Category for Shelf Bin Set 3pc" })).toHaveTextContent("Choose category");
    expect(header("Beverages")).toHaveAttribute("aria-expanded", "false");
    expect(header("Beverages")).toHaveTextContent("$42.97");
    expect(within(header("Beverages")).getByText("Sparkling Wtr, Cold Brew")).toBeInTheDocument();
    expect(screen.queryByText("Olive Oil 2L")).not.toBeInTheDocument();
  });

  it("has no card for them when every item has a category", async () => {
    serve(order({ items: items.slice(0, 4) }));
    render(OrderDetail, { orderId: "x" });
    await screen.findByText("Total");
    expect(screen.queryByText(/a category$/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Suggest categories" })).not.toBeInTheDocument();
  });

  it("opens and closes a category from the keyboard", async () => {
    serve(order());
    render(OrderDetail, { orderId: "x" });
    (await screen.findByRole("button", { name: /^Beverages/ })).focus();
    await userEvent.keyboard("{Enter}");
    expect(header("Beverages")).toHaveAttribute("aria-expanded", "true");
    expect(within(header("Beverages")).queryByText(/Sparkling Wtr/)).not.toBeInTheDocument();
    const list = screen.getByRole("list", { name: "Beverages items" });
    const lines = within(list).getAllByRole("listitem");
    expect(lines.map((l) => l.textContent!.replace(/\s+/g, " ").trim())).toEqual(["Sparkling Wtr 35/12oz $14.99", "2× Cold Brew 6/11oz $27.98"]);
    expect(within(list).getByRole("combobox", { name: /^Category for Cold Brew 6\/11oz/ })).toHaveAccessibleDescription("$27.98");
    await userEvent.keyboard(" ");
    expect(header("Beverages")).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("list", { name: "Beverages items" })).not.toBeInTheDocument();
  });

  it("picks an item's category from its row, with the message's Undo", async () => {
    const was = { items: [{ id: 2 }] };
    serve(order(), { orders: 2, was });
    render(OrderDetail, { orderId: "x" });
    await userEvent.click(await screen.findByRole("button", { name: /^Pantry/ }));
    await userEvent.click(screen.getByRole("combobox", { name: /^Category for Olive Oil 2L/ }));
    await userEvent.click(await screen.findByRole("option", { name: /Shopping/ }));
    await waitFor(() => expect(api).toHaveBeenCalledWith("/api/retail/items/2", { method: "POST", body: { category: "Shopping" } }));
    await waitFor(() => expect(toast).toHaveBeenCalledWith("Olive Oil 2L → Shopping · 2 orders", expect.anything()));
    await (vi.mocked(toast).mock.calls.at(-1)![1] as unknown as { action: { onClick: () => Promise<void> } }).action.onClick();
    expect(api).toHaveBeenCalledWith("/api/retail/items/2/restore", { method: "POST", body: { was } });
  });

  it("lists the order's lines, the shortened receipt number and the store's link", async () => {
    serve(order({ shipping: 3 }));
    render(OrderDetail, { orderId: "x" });
    await screen.findByText("Total");
    const totals = document.querySelector("[data-order-totals]")!;
    expect([...totals.children].map((c) => c.textContent!.replace(/\s+/g, " ").trim())).toEqual(["Items $97.44", "Shipping $3.00", "Tax $6.41", "Total $103.85"]);
    expect(screen.getByText("Receipt 2100…0017")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open on costco.com" })).toBeInTheDocument();
  });

  it("says Click where the device can hover", async () => {
    vi.stubGlobal("matchMedia", (q: string) => ({ matches: q === "(hover: hover)", addEventListener: () => {}, removeEventListener: () => {} }));
    serve(order());
    render(OrderDetail, { orderId: "x" });
    expect(await screen.findByText("Click an item to change its category. It applies in every order.")).toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it("shows only a filter's categories until asked for all, the uncategorized ones with the rest", async () => {
    serve(order());
    render(OrderDetail, { orderId: "x", family: ["Pantry"] });
    await screen.findByText("Total");
    expect(rows()).toEqual(["Pantry"]);
    expect(screen.queryByText("1 item needs a category")).not.toBeInTheDocument();
    expect(screen.getByText("+ ~$1.94 tax & shipping")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Show all 5 items" }));
    expect(rows()).toEqual(["Beverages", "Pantry"]);
    expect(screen.getByText("1 item needs a category")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Only the Pantry items" }));
    expect(rows()).toEqual(["Pantry"]);
  });

  it("says in place of the list that the items haven't been read", async () => {
    serve(order({ items: [], details: 0 }));
    render(OrderDetail, { orderId: "x" });
    expect(await screen.findByText("Runway hasn't read this order's items yet; they come with the next import.")).toBeInTheDocument();
    expect(screen.queryByText("Total")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open on costco.com" })).toBeInTheDocument();
  });
});

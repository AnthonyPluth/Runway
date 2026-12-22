// @vitest-environment jsdom
import { render, screen, waitFor, within } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", () => ({ api: vi.fn(), newPage: vi.fn() }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));
vi.mock("$lib/categories.svelte", () => ({ loadCategories: vi.fn(async () => {}), categories: { list: [] }, catLabel: (x: string) => x, categoryGroups: () => [], catLook: (n: string) => ({ icon: n === "Groceries" ? "🛒" : "🏷️", color: "gray" }) }));

import { api } from "$lib/api";
import { toast } from "svelte-sonner";
import OrderDetail from "./OrderDetail.svelte";

const undo = () => (vi.mocked(toast).mock.calls.at(-1)![1] as unknown as { action: { onClick: () => Promise<void> } }).action.onClick();

beforeEach(() => { vi.mocked(api).mockReset(); vi.mocked(toast).mockClear(); });

describe("an order's link to the store", () => {
  it.each([["amazon", "amazon.com"], ["target", "target.com"], ["costco", "costco.com"]])("names the right site for %s", async (retailer, site) => {
    vi.mocked(api).mockResolvedValue({ id: "x", retailer, channel: "store", order_number: "1", placed: "2026-09-26", total: 10, items: [], charges: [],
      url: `https://www.${site}/orders` } as never);
    render(OrderDetail, { orderId: "x" });
    const link = await screen.findByRole("link", { name: `Open on ${site}` });
    expect(link).toHaveAttribute("href", `https://www.${site}/orders`);
  });
});

describe("an emailed receipt", () => {
  const receipt = { id: "receipt:m1", retailer: "receipt", channel: "email", order_number: "m1", placed: "2026-09-26", total: 12.5, details: 1,
    payee: "Fernhill Outfitters", url: "https://mail.google.com/mail/?authuser=sam%40example.com#all/m1",
    items: [{ id: 1, title: "Trail socks", quantity: 1, amount: 12.5, category: "Shopping" }],
    charges: [{ id: "receipt|m1", amount: -12.5, date: "2026-09-26", tx_id: "t1", payee: "Fernhill Outfitters", posted: "2026-09-26", account_name: "Visa", applied: "category" }] };

  const open = async () => userEvent.click(await screen.findByRole("button", { name: /Shopping/ }));

  it("is headed by the payee, says it came from your email, links the email and is unpaired with Not this receipt", async () => {
    vi.mocked(api).mockResolvedValue(receipt as never);
    render(OrderDetail, { orderId: "receipt:m1", page: true });
    expect(await screen.findByRole("heading", { name: "Fernhill Outfitters" })).toBeInTheDocument();
    expect(screen.getByText("Sep 26, 2026 · From your email receipt")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the email" })).toHaveAttribute("href", receipt.url);
    await open();
    expect(screen.getByRole("combobox", { name: /^Category for Trail socks/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Not this receipt" })).toBeInTheDocument();
    expect(screen.queryByText(/^(Receipt|Order) m1|Open on/)).not.toBeInTheDocument();
  });

  it("keeps From your email receipt under a row, with no store header", async () => {
    vi.mocked(api).mockResolvedValue(receipt as never);
    render(OrderDetail, { orderId: "receipt:m1" });
    expect(await screen.findByText("From your email receipt")).toBeInTheDocument();
    expect(screen.queryByRole("heading")).not.toBeInTheDocument();
  });

  it("has no link once its mailbox is gone", async () => {
    vi.mocked(api).mockResolvedValue({ ...receipt, url: null } as never);
    render(OrderDetail, { orderId: "receipt:m1" });
    await screen.findByText("From your email receipt");
    expect(screen.queryByRole("link", { name: /Open/ })).not.toBeInTheDocument();
  });

  it("leaves a store order's wording as it was", async () => {
    vi.mocked(api).mockResolvedValue({ ...receipt, id: "x", retailer: "amazon", channel: "online", order_number: "111-1", payee: undefined, url: "https://www.amazon.com" } as never);
    render(OrderDetail, { orderId: "x", page: true });
    expect(await screen.findByText("Order 111-1")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Amazon" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open on amazon.com" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Not this transaction" })).toBeInTheDocument();
    expect(screen.queryByText(/From your email receipt/)).not.toBeInTheDocument();
  });
});

describe("a receipt opened from a category filter", () => {
  const order = { id: "x", retailer: "amazon", order_number: "1", placed: "2026-09-26", total: 110, subtotal: 100, details: 1, url: "https://www.amazon.com", charges: [],
    items: [{ id: 1, title: "Tea", quantity: 1, amount: 30, category: "Groceries" }, { id: 2, title: "Lamp", quantity: 1, amount: 70, category: "Shopping" }] };

  it("shows only that category's items, their share of tax and shipping, and the rest on asking", async () => {
    vi.mocked(api).mockResolvedValue(order as never);
    render(OrderDetail, { orderId: "x", family: ["Groceries"] });
    expect(await screen.findByText("Tea")).toBeInTheDocument();
    expect(screen.queryByText("Lamp")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Shopping/ })).not.toBeInTheDocument();
    expect(screen.getByText("+ ~$3.00 tax & shipping")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Show all 2 items" }));
    expect(screen.getByText("Lamp")).toBeInTheDocument();
  });

  it("says tax and shipping without a figure when the order doesn't give its subtotal", async () => {
    vi.mocked(api).mockResolvedValue({ ...order, subtotal: null } as never);
    render(OrderDetail, { orderId: "x", family: ["Groceries"] });
    expect(await screen.findByText("+ tax & shipping")).toBeInTheDocument();
  });
});

describe("changing something in an order", () => {
  it("keeps the order on screen while it loads again, instead of falling back to Loading…", async () => {
    const order = { id: "x", retailer: "costco", channel: "store", order_number: "77", placed: "2026-09-26", total: 10, details: 1, url: "https://www.costco.com",
      items: [], charges: [{ id: "c1", amount: -10, date: "2026-09-26", tx_id: "t1", payee: "Costco", posted: "2026-09-26", account_name: "Visa", applied: null }] };
    let reload: (v: unknown) => void = () => {};
    vi.mocked(api).mockImplementation((async (path: string, opts?: { method?: string }) => {
      if (opts?.method === "POST") return { ok: true };
      if (path.startsWith("/api/retail/orders/")) return vi.mocked(api).mock.calls.filter((c) => String(c[0]).startsWith("/api/retail/orders/")).length > 1
        ? new Promise((res) => { reload = res; }) : order;
      return {};
    }) as never);
    const onchange = vi.fn();
    render(OrderDetail, { orderId: "x", onchange });
    await userEvent.click(await screen.findByRole("button", { name: "Not this transaction" }));
    await waitFor(() => expect(onchange).toHaveBeenCalled());
    await waitFor(() => expect(vi.mocked(api).mock.calls.filter((c) => String(c[0]).startsWith("/api/retail/orders/"))).toHaveLength(2));
    expect(screen.queryByText("Loading…")).not.toBeInTheDocument();
    expect(screen.getByText("Receipt 77")).toBeInTheDocument();
    reload({ ...order, charges: [] });
    expect(await screen.findByText("No card charges for this order yet.")).toBeInTheDocument();
  });
});

describe("the AI's suggestions for an order's items", () => {
  const order = (items: unknown[]) => ({ id: "x", retailer: "costco", channel: "store", order_number: "77", placed: "2026-09-26", total: 10, details: 1, url: "https://www.costco.com",
    items, charges: [] });
  const item = (id: number, title: string, category: string | null) => ({ id, title, amount: 5, quantity: 1, category, category_source: category ? "manual" : null });

  it("offers each suggestion and creates a proposed new category when you use it", async () => {
    let items = [item(1, "BANANAS", null), item(2, "KS PAPER TOWEL", null), item(3, "MILK", "Groceries")];
    vi.mocked(api).mockImplementation((async (path: string) => {
      if (path === "/api/retail/orders/x/suggest") return [{ item_id: 1, category: "Groceries", new_category: null }, { item_id: 2, category: null, new_category: { name: "Paper Goods", parent: "Groceries" } }];
      if (path.startsWith("/api/retail/items/")) { items = items.map((x) => (x.id === 2 ? { ...x, category: "Paper Goods" } : x)); return { category: "Paper Goods", created: true, orders: 1 }; }
      if (path.startsWith("/api/retail/orders/")) return order(items);
      return {};
    }) as never);
    render(OrderDetail, { orderId: "x" });
    expect(await screen.findByText("2 items need a category")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Suggest categories" })).toHaveLength(1);
    await userEvent.click(screen.getByRole("button", { name: "Suggest categories" }));
    expect(await screen.findByRole("button", { name: "Use Groceries for Bananas" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Create Paper Goods and use it for KS Paper Towel" }));
    await waitFor(() => expect(vi.mocked(api).mock.calls.some((c) => c[0] === "/api/retail/items/2")).toBe(true));
    const call = vi.mocked(api).mock.calls.find((c) => c[0] === "/api/retail/items/2")!;
    expect((call[1] as { body: unknown }).body).toEqual({ new_category: { name: "Paper Goods", parent: "Groceries" } });
    await waitFor(() => expect(screen.queryByRole("button", { name: /Create Paper Goods/ })).not.toBeInTheDocument());
  });

  it("doesn't offer to suggest when every item has a category", async () => {
    vi.mocked(api).mockResolvedValue(order([item(1, "MILK", "Groceries")]) as never);
    render(OrderDetail, { orderId: "x" });
    await screen.findByRole("button", { name: /Groceries/ });
    expect(screen.queryByRole("button", { name: "Suggest categories" })).not.toBeInTheDocument();
  });
});

describe("undo and failures", () => {
  const order = { id: "x", retailer: "amazon", order_number: "1", placed: "2026-09-26", total: 10, subtotal: 10, details: 1, url: "https://www.amazon.com",
    items: [{ id: 7, title: "Tea", quantity: 1, amount: 10, category: "Groceries", category_source: "manual" }],
    charges: [{ id: "c1", amount: -10, date: "2026-09-26", tx_id: "t1", payee: "Amazon", posted: "2026-09-26", account_name: "Visa", applied: null }] };
  const serveOrder = (reply: unknown) => vi.mocked(api).mockImplementation((async (path: string, opts?: { method?: string }) => {
    if (opts?.method === "POST") return reply;
    if (path.startsWith("/api/retail/orders/")) return order;
    return {};
  }) as never);

  it("says a picked category applies to the item in every order", async () => {
    serveOrder({});
    render(OrderDetail, { orderId: "x" });
    expect(await screen.findByText("Tap an item to change its category. It applies in every order.")).toBeInTheDocument();
  });

  it("undoes Not this transaction with what the server sent back", async () => {
    const was = { charge: { id: "c1", tx_id: "t1" }, tx: [{ id: "t1" }] };
    serveOrder({ ok: true, was });
    const onchange = vi.fn();
    render(OrderDetail, { orderId: "x", onchange });
    await userEvent.click(await screen.findByRole("button", { name: "Not this transaction" }));
    await waitFor(() => expect(toast).toHaveBeenCalledWith("Unmatched, and the transaction is back as it was", expect.objectContaining({ action: expect.anything() })));
    await undo();
    expect(api).toHaveBeenCalledWith("/api/retail/charges/c1/restore", { method: "POST", body: { was } });
    expect(onchange).toHaveBeenCalledTimes(2);
  });

  it("undoes Split by items", async () => {
    vi.mocked(api).mockImplementation((async (path: string, opts?: { method?: string }) => {
      if (opts?.method === "POST") return { result: "split", was: { charge: { id: "c1" } } };
      if (path.startsWith("/api/retail/orders/")) return { ...order, items: [...order.items, { id: 8, title: "Lamp", quantity: 1, amount: 0, category: "Shopping" }] };
      return {};
    }) as never);
    render(OrderDetail, { orderId: "x" });
    await userEvent.click(await screen.findByRole("button", { name: "Split by items" }));
    await waitFor(() => expect(toast).toHaveBeenCalledWith("Split by items", expect.anything()));
    await undo();
    expect(api).toHaveBeenCalledWith("/api/retail/charges/c1/restore", { method: "POST", body: { was: { charge: { id: "c1" } } } });
  });

  it("offers to try again when the order couldn't be loaded", async () => {
    let fail = true;
    vi.mocked(api).mockImplementation((async () => { if (fail) throw new Error("Can’t reach Runway."); return order; }) as never);
    render(OrderDetail, { orderId: "x" });
    expect(await screen.findByText(/Can’t reach Runway\./)).toBeInTheDocument();
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Tea")).toBeInTheDocument();
  });

  it("says an order that isn't there any more isn't, with a way back on its page", async () => {
    vi.mocked(api).mockRejectedValue(Object.assign(new Error("Order not found"), { status: 404 }));
    render(OrderDetail, { orderId: "nope", page: true });
    expect(await screen.findByText("This order isn’t here any more.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Back to Settings" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  });
});

describe("an order's card charges", () => {
  const charge = (extra: object) => ({ id: "c1", amount: -20, date: "2026-09-26", payment: "Visa", tx_id: null, ...extra });
  const order = (charges: object[]) => ({ id: "x", retailer: "costco", channel: "store", order_number: "77", placed: "2026-09-26", total: 30, details: 1,
    payment: "Visa", url: "https://www.costco.com", items: [{ id: 1, title: "TEA T1H2", quantity: 1, amount: 30, category: "Groceries" }], charges });
  const paid = { tx_id: "t1", payee: "Costco", posted: "2026-09-27", account_name: "Rewards Visa", applied: "split" };

  it("is headed by the store, the date, In store and how it was paid", async () => {
    vi.mocked(api).mockResolvedValue(order([]) as never);
    render(OrderDetail, { orderId: "x", page: true });
    expect(await screen.findByRole("heading", { name: "Costco" })).toBeInTheDocument();
    expect(screen.getByText("Sep 26, 2026 · In store · Visa")).toBeInTheDocument();
    expect(screen.getByText("No card charges for this order yet.")).toBeInTheDocument();
  });

  it("opens a matched charge's transaction, and leaves its date and amount out while it's the only one", async () => {
    vi.mocked(api).mockResolvedValue(order([charge(paid)]) as never);
    render(OrderDetail, { orderId: "x" });
    const card = await screen.findByRole("link", { name: /Matched to Costco, Sep\s27/ });
    expect(card).toHaveAttribute("href", "#transactions/t1");
    expect(within(card).getByText("Rewards Visa · split by items")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Split by items" })).not.toBeInTheDocument();
  });

  it("starts each card with its own date and amount when there are several, and offers candidates for the unmatched one", async () => {
    vi.mocked(api).mockImplementation((async (path: string, opts?: { method?: string }) => {
      if (opts?.method === "POST") return {};
      if (path.endsWith("/candidates")) return [{ id: "t9", posted: "2026-09-28", amount: -10, payee: "Costco Gas", account_name: "Checking" }];
      return order([charge({ ...paid, applied: "category" }), charge({ id: "c2", amount: -10 })]);
    }) as never);
    render(OrderDetail, { orderId: "x" });
    expect(await screen.findByText(/^Sep\s26 · \$20\.00 · Rewards Visa · categorized by items$/)).toBeInTheDocument();
    expect(screen.getByText("No matching transaction")).toBeInTheDocument();
    expect(screen.getByText(/^Sep\s26 · \$10\.00 · Not posted yet, or a card not in Runway$/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Pick one" }));
    await userEvent.click(await screen.findByRole("button", { name: /Costco Gas/ }));
    expect(api).toHaveBeenCalledWith("/api/retail/charges/c2/link", { method: "POST", body: { tx_id: "t9" } });
  });

  it("says a refund was matched", async () => {
    vi.mocked(api).mockResolvedValue(order([charge(paid), charge({ ...paid, id: "r1", amount: 5, tx_id: "t2", applied: null, posted: "2026-09-29" })]) as never);
    render(OrderDetail, { orderId: "x" });
    expect(await screen.findByRole("link", { name: /Refund matched to Costco, Sep\s29/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Split by items" })).not.toBeInTheDocument();
  });
});

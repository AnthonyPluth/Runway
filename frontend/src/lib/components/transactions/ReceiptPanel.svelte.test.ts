// @vitest-environment jsdom
import { render, screen, waitFor, within } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", () => ({ api: vi.fn().mockResolvedValue({}), newPage: vi.fn() }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));

import { api } from "$lib/api";
import { toast } from "svelte-sonner";
import { app } from "$lib/app.svelte";
import { categories } from "$lib/categories.svelte";
import { category, tx, txOrder, txSplit } from "../../../test/fixtures";
import TxPanel from "./TxPanel.svelte";
import type { Tx } from "./types";

// A transaction's receipt in its details (ReceiptPanel inside TxPanel), with the mock's made-up emailed receipt: seven
// items in three categories, tax and a total of $86.42.
const items = [["Bananas", 2.49, "Groceries"], ["Milk, 1 gal", 4.29, "Groceries"], ["Oat cereal", 5.99, "Groceries"],
  ["Chicken thighs", 13.47, "Groceries"], ["Kids’ rain jacket", 34, "Clothing"], ["Paper towels, 12 pk", 14.99, "Household"],
  ["Dish soap", 5.39, "Household"]].map(([title, amount, category], i) => ({ id: i + 1, title, quantity: 1, amount, category }));
const charge = (extra: Record<string, unknown> = {}) => ({ id: "receipt|m1", amount: -86.42, date: "2026-12-14", tx_id: "t1", payee: "Target",
  posted: "2026-12-14", account_name: "Rewards Visa", applied: null, ...extra });
const order = (extra: Record<string, unknown> = {}) => ({ id: "receipt:m1", retailer: "receipt", channel: "email", order_number: "m1",
  placed: "2026-12-14", total: 86.42, subtotal: 80.62, tax: 5.8, details: 1, payee: "Target",
  url: "https://mail.google.com/mail/?authuser=sam%40example.com#all/m1", items, charges: [charge()], ...extra });
const charged = (extra: Partial<Tx> = {}) => tx({ payee: "Target", amount: -86.42, category: "Shopping",
  retail: txOrder({ order_id: "receipt:m1", charge_id: "receipt|m1", retailer: "receipt", items: 7 }), ...extra });
const splitTx = () => charged({ is_split: 1, splits: [txSplit("Clothing", -36.45), txSplit("Groceries", -28.13, { id: 2 }), txSplit("Household", -21.84, { id: 3 })] });

const show = (t: Tx, extra: Record<string, unknown> = {}) => {
  const p = { t, side: true, recurring: [], onsave: vi.fn().mockResolvedValue(true), onchanged: vi.fn(), onclose: vi.fn(), ...extra };
  return { p, ...render(TxPanel, p) };
};
/** Serve the order, and `reply` (or a failure) to every POST. */
function serve(o: unknown, reply: unknown = {}) {
  vi.mocked(api).mockImplementation((async (path: string, opts?: { method?: string }) => {
    if (opts?.method === "POST") { if (reply instanceof Error) throw reply; return reply; }
    if (path.startsWith("/api/retail/orders/")) return o;
    return {};
  }) as never);
}
const lastToast = () => vi.mocked(toast).mock.calls.at(-1)!;
const undo = () => (lastToast()[1] as unknown as { action: { onClick: () => Promise<void> } }).action.onClick();
/** Each category's line in an order's list: its name and amount. */
const parts = (box: HTMLElement) => [...box.querySelectorAll<HTMLElement>("[data-order-category]")]
  .map((e) => `${e.dataset.orderCategory} ${e.querySelector("button")!.textContent!.match(/\$[\d.,]+/)![0]}`);
const posts = (path: string) => vi.mocked(api).mock.calls.filter((c) => c[0] === path);

beforeEach(() => {
  categories.list = ["Groceries", "Clothing", "Household", "Shopping"].map((n) => category(n));
  app.state = { connected: true };
  vi.mocked(api).mockReset().mockResolvedValue({});
  vi.mocked(toast).mockClear(); vi.mocked(toast.success).mockClear(); vi.mocked(toast.error).mockClear();
});

describe("a transaction's receipt", () => {
  it("shows the Gmail receipt's items with their categories and prices, the tax and the total", async () => {
    serve(order());
    show(charged());
    const box = await screen.findByRole("region", { name: "Receipt from Gmail" });
    expect(within(box).getByText("Email receipt · Dec 14")).toBeInTheDocument();
    expect(within(box).getByRole("button", { name: /^Groceries/ })).toHaveTextContent("$26.24");
    await userEvent.click(within(box).getByRole("button", { name: /^Clothing/ }));
    expect(within(box).getByRole("combobox", { name: /^Category for Kids’ rain jacket(:|$)/ })).toHaveAccessibleDescription("$34.00");
    const totals = [...box.querySelector("[data-order-totals]")!.children].map((c) => c.textContent!.replace(/\s+/g, " ").trim());
    expect(totals.slice(0, 3)).toEqual(["Items $80.62", "Tax $5.80", "Total $86.42"]);
    expect(within(box).getByRole("link", { name: "Open the email" })).toHaveAttribute("href", order().url);
    expect(within(box).getByRole("button", { name: "Not this receipt" })).toBeInTheDocument();
    expect(within(box).getByRole("button", { name: "Split by items" })).toBeEnabled();
    // Not split yet: no summary, and the row's own Split stays.
    expect(screen.queryByText("Split by receipt items")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Split" })).toBeInTheDocument();
  });

  it("shows nothing about receipts when the transaction has none", () => {
    show(tx());
    expect(document.querySelector("[data-receipt]")).toBeNull();
    expect(screen.queryByText(/receipt/i)).not.toBeInTheDocument();
    expect(vi.mocked(api).mock.calls.some((c) => String(c[0]).startsWith("/api/retail/"))).toBe(false);
  });

  it("says the receipt couldn't be loaded, and Retry loads it", async () => {
    let fail = true;
    vi.mocked(api).mockImplementation((async () => { if (fail) throw new Error("Can’t reach Runway."); return order(); }) as never);
    show(charged());
    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn’t load the receipt: Can’t reach Runway.");
    fail = false;
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("region", { name: "Receipt from Gmail" })).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});

describe("split by items", () => {
  const was = { charge: { id: "receipt|m1", tx_id: "t1", applied: null }, tx: [{ id: "t1", category: "Shopping" }] };

  it("splits it, then shows the split by category (items, tax, amounts) with Edit split and Undo split", async () => {
    serve(order());
    const { p, rerender } = show(charged());
    const button = await screen.findByRole("button", { name: "Split by items" });
    // The order loads again with its charge applied, and the list with the transaction split.
    serve(order({ charges: [charge({ applied: "split" })] }), { result: "split", was });
    await userEvent.click(button);
    await waitFor(() => expect(posts("/api/retail/charges/receipt%7Cm1/apply")).toHaveLength(1));
    expect(lastToast()[0]).toBe("Split by items");
    expect(p.onchanged).toHaveBeenCalled();
    await rerender({ t: splitTx() });
    const split = await screen.findByRole("region", { name: "Split by receipt items" });
    expect(within(split).getByRole("heading", { name: "Split by receipt items" })).toBeInTheDocument();
    expect(within(split).getByText("Email receipt, Dec 14 · tax included")).toBeInTheDocument();
    // One list, not the split above the receipt: each category's part, largest first.
    expect(within(split).queryByRole("img")).not.toBeInTheDocument();
    expect(parts(split)).toEqual(["Clothing $36.45", "Groceries $28.13", "Household $21.84"]);
    expect(within(split).getByRole("button", { name: "Edit split" })).toBeEnabled();
    expect(within(split).getByRole("button", { name: "Undo split" })).toBeInTheDocument();
    expect(within(split).queryByRole("button", { name: "Not this receipt" })).not.toBeInTheDocument();
    // The receipt's own Edit split replaces the row's.
    expect(screen.getAllByRole("button", { name: /^(Edit split|Split)$/ })).toHaveLength(1);
    expect(screen.queryByRole("button", { name: "Split by items" })).not.toBeInTheDocument();
  });

  it("ends each open category with its share of tax, so it adds up to its part of the charge to the cent", async () => {
    serve(order({ charges: [charge({ applied: "split" })] }));
    show(splitTx());
    const split = await screen.findByRole("region", { name: "Split by receipt items" });
    const cents = (e: Element) => Math.round(Number(e.textContent!.trim().match(/\$([\d.]+)$/)![1]) * 100);
    let sum = 0;
    for (const [name, part] of [["Clothing", 3645], ["Groceries", 2813], ["Household", 2184]] as const) {
      await userEvent.click(within(split).getByRole("button", { name: new RegExp(`^${name}`) }));
      const lines = within(within(split).getByRole("list", { name: `${name} items` })).getAllByRole("listitem");
      expect(lines.at(-1)).toHaveTextContent(/^Share of tax/);
      expect(lines.reduce((n, l) => n + cents(l), 0)).toBe(part);
      sum += part;
    }
    expect(sum).toBe(8642);
    expect(split.querySelector("[data-order-totals]")).toHaveTextContent(/Total\s*\$86\.42/);
    expect(within(split).getByRole("button", { name: "Not this receipt" })).toBeInTheDocument();
  });

  it("keeps the separate section when the split's categories aren't the items'", async () => {
    serve(order({ charges: [charge({ applied: "split" })] }));
    show(charged({ is_split: 1, splits: [txSplit("Shopping", -36.45), txSplit("Groceries", -28.13, { id: 2 }), txSplit("Household", -21.84, { id: 3 })] }));
    const split = await screen.findByRole("region", { name: "Split by receipt items" });
    expect(within(split).getByRole("img")).toHaveAccessibleName(/^Split by receipt items: Shopping 42%/);
    expect(screen.getByRole("region", { name: "Receipt from Gmail" })).toBeInTheDocument();
  });

  it("shows no item counts while an item has no category, since the server put it in a line it doesn't name", async () => {
    const loose = items.map((x) => (x.title === "Dish soap" ? { ...x, category: null } : x));
    serve(order({ items: loose, charges: [charge({ applied: "split" })] }));
    show(splitTx());
    const split = await screen.findByRole("region", { name: "Split by receipt items" });
    const rows = within(split).getAllByRole("listitem");
    expect(rows.map((r) => r.textContent!.replace(/\s+/g, " ").trim())).toEqual(["Clothing −$36.45", "Groceries −$28.13", "Household −$21.84"]);
  });

  const lines = (rows: HTMLElement[]) => rows.map((r) => r.textContent!.replace(/\s+/g, " ").trim());

  it("shows no item counts when the charge is one shipment of an order paid in several", async () => {
    const mixed = [["Desk lamp", 20, "Groceries"], ["Dish rack", 30, "Household"], ["Tea sampler", 60, "Groceries"]]
      .map(([title, amount, category], i) => ({ id: i + 1, title, quantity: 1, amount, category }));
    serve(order({ items: mixed, total: 110, subtotal: 110, tax: 0, charges: [charge({ amount: -50, applied: "split" }), charge({ id: "receipt|m2", amount: -60, tx_id: "t2" })] }));
    show(charged({ amount: -50, is_split: 1, splits: [txSplit("Groceries", -20), txSplit("Household", -30, { id: 2 })] }));
    const split = await screen.findByRole("region", { name: "Split by receipt items" });
    expect(lines(within(split).getAllByRole("listitem"))).toEqual(["Groceries −$20.00", "Household −$30.00"]);
  });

  it("shows no item counts when an item has no price, since the server leaves it out of the split", async () => {
    const free = items.map((x) => (x.title === "Dish soap" ? { ...x, amount: 0 } : x));
    serve(order({ items: free, charges: [charge({ applied: "split" })] }));
    show(splitTx());
    const split = await screen.findByRole("region", { name: "Split by receipt items" });
    expect(lines(within(split).getAllByRole("listitem"))).toEqual(["Clothing −$36.45", "Groceries −$28.13", "Household −$21.84"]);
  });

  it("keeps a split whose amounts were edited by hand in its own section, with each line's count and parts in one category added up", async () => {
    serve(order({ charges: [charge({ applied: "split" })] }));
    show(charged({ is_split: 1, splits: [txSplit("Clothing", -37.45), txSplit("Groceries", -27.03, { id: 2, note: "food" }),
      txSplit("Household", -21.84, { id: 3 }), txSplit("Groceries", -0.1, { id: 4, note: "bag" })] }));
    const split = await screen.findByRole("region", { name: "Split by receipt items" });
    expect(within(split).getByRole("img")).toHaveAccessibleName(/^Split by receipt items: Clothing 43%, Groceries 31%, Household 25%$/);
    expect(lines(within(split).getAllByRole("listitem"))).toEqual(["Clothing 1 item + tax −$37.45", "Groceries 4 items + tax −$27.13", "Household 2 items + tax −$21.84"]);
    expect(screen.getByRole("region", { name: "Receipt from Gmail" })).toBeInTheDocument();
  });

  it("Undo split puts back exactly what was there", async () => {
    serve(order());
    const { rerender } = show(charged());
    const button = await screen.findByRole("button", { name: "Split by items" });
    serve(order({ charges: [charge({ applied: "split" })] }), { result: "split", was });
    await userEvent.click(button);
    await rerender({ t: splitTx() });
    const undoButton = await screen.findByRole("button", { name: "Undo split" });
    serve(order(), { ok: true });
    await userEvent.click(undoButton);
    await waitFor(() => expect(api).toHaveBeenCalledWith("/api/retail/charges/receipt%7Cm1/restore", { method: "POST", body: { was } }));
    expect(lastToast()[0]).toBe("Split undone");
    await rerender({ t: charged() });
    expect(await screen.findByRole("button", { name: "Split by items" })).toBeInTheDocument();
    expect(screen.queryByText("Split by receipt items")).not.toBeInTheDocument();
  });

  it("the toast's Undo puts it back too", async () => {
    serve(order(), { result: "split", was });
    show(charged());
    await userEvent.click(await screen.findByRole("button", { name: "Split by items" }));
    await waitFor(() => expect(lastToast()[0]).toBe("Split by items"));
    await undo();
    expect(api).toHaveBeenCalledWith("/api/retail/charges/receipt%7Cm1/restore", { method: "POST", body: { was } });
  });

  it("opens the split editor from the receipt's Edit split", async () => {
    serve(order({ charges: [charge({ applied: "split" })] }));
    show(splitTx());
    const split = await screen.findByRole("region", { name: "Split by receipt items" });
    await userEvent.click(within(split).getByRole("button", { name: "Edit split" }));
    expect(screen.getByRole("form", { name: "Split Target" })).toBeInTheDocument();
    expect(screen.getByText("Split $86.42")).toBeInTheDocument();
  });

  it("says when splitting failed, leaves the transaction as it was, and Retry tries again", async () => {
    serve(order(), new Error("Database is busy"));
    const { p } = show(charged());
    await userEvent.click(await screen.findByRole("button", { name: "Split by items" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn’t split it by items, so it’s as it was: Database is busy");
    expect(p.onchanged).not.toHaveBeenCalled();
    expect(toast).not.toHaveBeenCalled();
    serve(order(), { result: "split", was });
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(lastToast()[0]).toBe("Split by items"));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(posts("/api/retail/charges/receipt%7Cm1/apply")).toHaveLength(2);
  });

  it("can't be split while the transaction couldn't be refreshed", async () => {
    serve(order());
    show(charged(), { stale: "Network down" });
    const button = await screen.findByRole("button", { name: "Split by items" });
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute("title", "Refresh this transaction first");
    expect(screen.getByRole("button", { name: "Split" })).toBeDisabled();
  });

  it("can't edit a split by items while the transaction couldn't be refreshed", async () => {
    serve(order({ charges: [charge({ applied: "split" })] }));
    show(splitTx(), { stale: "Network down" });
    expect(await screen.findByRole("button", { name: "Edit split" })).toBeDisabled();
    expect(screen.queryByRole("form")).not.toBeInTheDocument();
  });
});

describe("not this receipt", () => {
  it("unpairs it, and Undo puts the pairing and the transaction back", async () => {
    const was = { charge: { id: "receipt|m1", tx_id: "t1" }, tx: [{ id: "t1" }] };
    serve(order(), { ok: true, was });
    const { p } = show(charged());
    await userEvent.click(await screen.findByRole("button", { name: "Not this receipt" }));
    await waitFor(() => expect(posts("/api/retail/charges/receipt%7Cm1/unlink")).toHaveLength(1));
    expect(lastToast()[0]).toBe("Unmatched, and the transaction is back as it was");
    expect(p.onchanged).toHaveBeenCalledTimes(1);
    await undo();
    expect(api).toHaveBeenCalledWith("/api/retail/charges/receipt%7Cm1/restore", { method: "POST", body: { was } });
    expect(p.onchanged).toHaveBeenCalledTimes(2);
  });

  it("gives a split transaction its own Edit split back once the receipt is gone, and Undo brings the receipt's back", async () => {
    const was = { charge: { id: "receipt|m1", tx_id: "t1", applied: "split" }, tx: [{ id: "t1" }] };
    serve(order({ charges: [charge({ applied: "split" })] }), { ok: true, was });
    const { rerender } = show(splitTx());
    await screen.findByRole("region", { name: "Split by receipt items" });
    expect(screen.getAllByRole("button", { name: /^(Edit split|Split)$/ })).toHaveLength(1);
    await userEvent.click(screen.getByRole("button", { name: "Not this receipt" }));
    await waitFor(() => expect(posts("/api/retail/charges/receipt%7Cm1/unlink")).toHaveLength(1));
    // The list reloads with the receipt gone (here the split stays, the hardest case: only the row's button can edit it).
    await rerender({ t: { ...splitTx(), retail: null } });
    expect(document.querySelector("[data-receipt]")).toBeNull();
    expect(screen.getByRole("button", { name: "Edit split" })).toBeEnabled();
    serve(order({ charges: [charge({ applied: "split" })] }), { ok: true });
    await undo();
    await rerender({ t: splitTx() });
    const split = await screen.findByRole("region", { name: "Split by receipt items" });
    expect(within(split).getByRole("button", { name: "Edit split" })).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /^(Edit split|Split)$/ })).toHaveLength(1);
  });

  it("gives an unsplit transaction its Split back once the receipt is gone", async () => {
    serve(order({ charges: [charge({ applied: "split" })] }), { ok: true, was: {} });
    const { rerender } = show(splitTx());
    await screen.findByRole("region", { name: "Split by receipt items" });
    await userEvent.click(screen.getByRole("button", { name: "Not this receipt" }));
    await waitFor(() => expect(posts("/api/retail/charges/receipt%7Cm1/unlink")).toHaveLength(1));
    await rerender({ t: charged({ retail: null }) });
    expect(screen.getByRole("button", { name: "Split" })).toBeEnabled();
  });

  it("says a store's order is not this transaction's in its own words", async () => {
    serve(order({ retailer: "target", channel: "store", order_number: "900-1", payee: null, url: "https://www.target.com/orders", payment: "Visa 1234" }));
    show(charged({ retail: txOrder({ order_id: "receipt:m1", charge_id: "receipt|m1", retailer: "target" }) }));
    const box = await screen.findByRole("region", { name: "Target" });
    expect(within(box).getByText("Visa 1234 · Dec 14")).toBeInTheDocument();
    expect(within(box).getByRole("button", { name: "Not this transaction" })).toBeInTheDocument();
    expect(within(box).getByRole("link", { name: "Open on target.com" })).toBeInTheDocument();
  });
});

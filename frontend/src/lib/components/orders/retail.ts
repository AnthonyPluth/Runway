// Amazon, Target and Costco orders and emailed receipts (runway/domain/retail/), shared by Transactions (an order under
// its charge) and Settings.

interface RetailItem {
  id: number; title: string; quantity: number; amount: number; department?: string | null;
  category?: string | null; category_source?: string | null; confidence?: number | null;
}
interface RetailCharge {
  id: string; date: string; amount: number; payment?: string | null; tx_id?: string | null; match_source?: string | null;
  applied?: "split" | "category" | null; posted?: string | null; payee?: string | null; description?: string | null; account_name?: string | null;
}
/** GET /api/retail/orders/{id} */
export interface RetailOrder {
  id: string; retailer: "amazon" | "target" | string; order_number: string; channel?: string | null; placed?: string | null;
  total?: number | null; subtotal?: number | null; tax?: number | null; shipping?: number | null; payment?: string | null;
  details?: number | boolean; items: RetailItem[]; charges: RetailCharge[];
  /** The store's page for it, or an emailed receipt's message in Gmail (none once its mailbox is disconnected). */
  url: string | null;
  /** An emailed receipt's: its transaction's payee, in place of a store's name. */
  payee?: string | null;
}
/** A transaction's order, as /api/transactions sends it (and a line of /api/retail's recent orders). */
export interface OrderSummary { order_id?: string; id?: string; retailer: string; channel?: string | null; items?: number }

export const STORES: Record<string, string> = { amazon: "Amazon", target: "Target", costco: "Costco" };
export const STORE_SITES: Record<string, string> = { amazon: "amazon.com", target: "target.com", costco: "costco.com" };
/** "Amazon · 3 items", "Target in store · 1 item" */
export const orderLabel = (o: OrderSummary) =>
  `${STORES[o.retailer] || o.retailer}${o.channel === "store" ? " in store" : ""}${o.items ? ` · ${o.items} item${o.items === 1 ? "" : "s"}` : ""}`;

/** An emailed receipt (domain/receipts.py), kept as an order of this retailer: it has no store, so it's named by its
 * transaction's payee and worded as a receipt. */
export const RECEIPT = "receipt";
export const isReceipt = (o: { retailer: string }) => o.retailer === RECEIPT;
/** The receipt button's label on a transaction: "Receipt: Amazon · 3 items", or an emailed one's "Receipt: <payee>". */
export const receiptLabel = (o: OrderSummary, payee: string) => `Receipt: ${isReceipt(o) ? payee : orderLabel(o)}`;
/** The receipt button's title: what pressing it does. */
export const receiptTitle = (o: OrderSummary, open: boolean) => {
  if (isReceipt(o)) return open ? "Hide the receipt" : "Show what was on this receipt";
  const store = o.retailer === "amazon" ? "Amazon" : o.retailer === "target" ? "Target" : "store";
  return open ? `Hide the ${store} order` : `Show what was in this ${store} order`;
};
/** An order's store: "Costco", or an emailed receipt's payee. */
export const storeName = (o: RetailOrder) => (isReceipt(o) ? o.payee || "Receipt" : STORES[o.retailer] || o.retailer);
/** The order's number as its foot line says it: "Receipt 2100…0017" for a purchase in store (a warehouse receipt's
 * number is shortened), "Order 111-…" online, and nothing for an emailed receipt, whose number is its message's id. */
export function numberLine(o: RetailOrder): string {
  if (isReceipt(o)) return "";
  const n = o.order_number.length > 20 ? `${o.order_number.slice(0, 4)}…${o.order_number.slice(-4)}` : o.order_number;
  return `${o.channel === "store" ? "Receipt" : "Order"} ${n}`;
}

// Costco's item names are the register's: capitals with stock codes ("SPARKLING WTR 35/12OZ T9H6P120"). These are a
// display rule only; what's stored, and what the server matches on, stay as they are.
const STOCK_CODE = /^(?:(?:P=?|T|H|SL|FY|CU|DOM)\d+)+$|^C\d$/;
const SMALL_SIZE = /^\dX\d$/;
const SIZE = /^\d+(?:[./x]\d+)*(?:oz|lbs?|g|kg|ml|l|ct|pk|pc|pr|qt|gal|ea|in|ft|mm|cm)?$/i;
const UNIT = /^(?:oz|lbs?|g|kg|ml|l|ct|pk|pc|pr|qt|gal|ea|in|ft|mm|cm)$/i;
const registers = (retailer: string, title: string) => retailer === "costco" && !/\p{Ll}/u.test(title);
function capitalised(word: string): string {
  if (word === "KS") return word;
  const low = word.toLowerCase();
  if (/^[\d./]*\dl$/.test(low)) return `${low.slice(0, -1)}L`;   // litres: "2L"
  return low.replace(/(?<=^|\(|\p{L}[&\-./+])\p{L}/gu, (c) => c.toUpperCase());
}
/** An item's name as it's shown: a Costco one without its stock codes, in capitalised lowercase. */
export function itemName(retailer: string, title: string): string {
  if (!registers(retailer, title)) return title;
  const words = title.trim().split(/\s+/);
  const code = words.map((w, n) => n > 0 && STOCK_CODE.test(w));
  const kept = words.filter((w, n) => !code[n] && !(n > 0 && SMALL_SIZE.test(w) && (code[n - 1] || code[n + 1])));
  return kept.join("") ? kept.map(capitalised).join(" ") : title;
}
/** The name in a category's line of names: a Costco one also without the sizes at its end. */
export function shortName(retailer: string, title: string): string {
  const name = itemName(retailer, title);
  if (!registers(retailer, title)) return name;
  const words = name.split(" ");
  while (words.length > 1) {
    if (SIZE.test(words.at(-1)!)) words.pop();
    else if (words.length > 2 && UNIT.test(words.at(-1)!) && SIZE.test(words.at(-2)!)) words.splice(-2);
    else break;
  }
  return words.join(" ");
}
/** The link to it: "Open on amazon.com", or "Open the email". */
export const orderLinkText = (o: RetailOrder) =>
  isReceipt(o) ? "Open the email" : `Open on ${STORE_SITES[o.retailer] || STORES[o.retailer] || o.retailer}`;
/** The action that unpairs a charge from its transaction. */
export const unlinkText = (o: RetailOrder) => (isReceipt(o) ? "Not this receipt" : "Not this transaction");

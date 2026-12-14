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
/** An order's heading: "Amazon order 111-…", "Target purchase 900-…", or an emailed receipt's payee. */
export const orderHeading = (o: RetailOrder) =>
  isReceipt(o) ? o.payee || "Receipt" : `${STORES[o.retailer] || o.retailer} ${o.channel === "store" ? "purchase" : "order"} ${o.order_number}`;
/** The link to it: "Open on amazon.com", or "Open the email". */
export const orderLinkText = (o: RetailOrder) =>
  isReceipt(o) ? "Open the email" : `Open on ${STORE_SITES[o.retailer] || STORES[o.retailer] || o.retailer}`;
/** The action that unpairs a charge from its transaction. */
export const unlinkText = (o: RetailOrder) => (isReceipt(o) ? "Not this receipt" : "Not this transaction");

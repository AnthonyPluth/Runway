// One store order or emailed receipt as a page shows it (OrderDetail under a row or in Settings, ReceiptPanel in a
// transaction's details): loading it, and the changes made from it (an item's category, the AI's suggestions, pairing
// a charge with a transaction, and what puts each back). After anything changes a transaction, `onchange` runs and
// the order loads again; it stays on screen meanwhile, so its rows update where they are.
import { actGet, act, errMsg } from "$lib/act";
import { api } from "$lib/api";
import { loadCategories } from "$lib/categories.svelte";
import { undoable } from "$lib/undo";
import { toast } from "svelte-sonner";
import type { RetailOrder } from "./retail";

export type Candidate = { id: string; posted: string; amount: number; payee?: string; description?: string; account_name?: string };
/** The AI's category (or a new one) for an item that has none: nothing is saved until it's used. */
export type Suggestion = { item_id: number; category: string | null; new_category: { name: string; parent: string | null } | null };
/** A change's reply: `was` is what its restore route puts back. */
export type Undoable = { was: unknown; orders?: number; result?: string };

export const chargePath = (id: string, what: string) => `/api/retail/charges/${encodeURIComponent(id)}/${what}`;

export class OrderView {
  order = $state<RetailOrder | null>(null);
  failed = $state("");
  /** There's no such order (it was deleted, or the address was never one). */
  missing = $state(false);
  picking = $state<Record<string, Promise<Candidate[]> | undefined>>({});
  suggestions = $state<Record<number, Suggestion>>({});
  asking = $state(false);

  constructor(private id: () => string, private onchange: () => (() => void) | undefined) {}

  load = async () => {
    try {
      this.order = await api<RetailOrder>(`/api/retail/orders/${encodeURIComponent(this.id())}`, { keep: true });
      this.failed = ""; this.missing = false;
    } catch (err) {
      this.failed = errMsg(err);
      this.missing = (err as { status?: number }).status === 404;
      if (this.missing) this.order = null;
    }
  };

  changed = () => { this.onchange()?.(); this.picking = {}; this.load(); };

  post = async <T = unknown>(path: string, body: unknown, msg: string | ((r: T) => string)) => {
    await act(async () => {
      const r = await api<T>(path, { method: "POST", body });
      toast.success(typeof msg === "string" ? msg : msg(r));
      this.changed();
    });
  };

  /** A change with an Undo: the reply's `was`, sent back to `restore` (the charge's or the item's), puts back exactly
   * what was there, the transactions it changed included. Resolves to the reply, or null when it failed (said in a
   * toast, or handed to `onError`). */
  undoablePost = async (path: string, restore: string, body: unknown, msg: (r: Undoable) => string,
    onError?: (message: string) => void): Promise<Undoable | null> => {
    const r = await actGet(() => api<Undoable>(path, { method: "POST", body }), onError ? { onError } : {});
    if (!r) return null;
    undoable(msg(r), async () => { await api(restore, { method: "POST", body: { was: r.was } }); this.changed(); });
    this.changed();
    return r;
  };

  suggest = async () => {
    this.asking = true;
    await act(async () => {
      const list = await api<Suggestion[]>(`/api/retail/orders/${encodeURIComponent(this.id())}/suggest`, { method: "POST" });
      this.suggestions = Object.fromEntries(list.map((s) => [s.item_id, s]));
      if (!list.length) toast("The AI had nothing to suggest");
    });
    this.asking = false;
  };

  useSuggestion = async (s: Suggestion) => {
    await act(async () => {
      const r = await api<{ category: string; created: boolean; orders: number }>(`/api/retail/items/${s.item_id}`,
        { method: "POST", body: s.new_category ? { new_category: s.new_category } : { category: s.category } });
      if (r.created) await loadCategories();
      toast.success(r.created ? `Created ${r.category} and saved` : "Saved");
      delete this.suggestions[s.item_id];
      this.changed();
    });
  };

  /** An item's category, picked by hand, with an Undo. */
  setItemCategory = (item: { id: number; title: string }, v: string) =>
    this.undoablePost(`/api/retail/items/${item.id}`, `/api/retail/items/${item.id}/restore`, { category: v },
      (r) => `${item.title} → ${v}${(r.orders ?? 0) > 1 ? ` · ${r.orders} orders` : ""}`);

  /** The transactions near a charge's date and amount, to pair it with one. */
  pick = (id: string) => {
    // A failed lookup reads as none found: the line under the charge says so.
    this.picking[id] = api<Candidate[]>(chargePath(id, "candidates"), { keep: true }).catch(() => []);
  };
}

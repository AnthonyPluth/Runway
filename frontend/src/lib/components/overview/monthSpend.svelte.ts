import { api } from "$lib/api";
import type { BudgetMonth } from "$lib/components/budget/types";
import { apiCall } from "$lib/contract";
import { thisMonth } from "$lib/format";
import type { Pace } from "./pace";

/** This month's spending: its pace against last month, and the month's budgets. */
export type Spend = [Pace, BudgetMonth];
export type MonthSpend = { readonly value: Promise<Spend> | Spend; readonly month: string; retry: () => void };

// What was last on screen, drawn at once when Overview is drawn afresh (after a change) until the new numbers arrive.
// A failed load clears it, so old numbers are never left looking current.
let last: Spend | null = null;

/** One request for the Overview's spending tile and its Budgets list, which share it. Call it while a component is set up. */
export function monthSpend(): MonthSpend {
  const month = thisMonth();
  const load = () => Promise.all([api<Pace>("/api/month_pace"), apiCall<"GET /api/budget">(`/api/budget?month=${month}`)]);
  const fresh = load();
  let value = $state.raw<Promise<Spend> | Spend>(last ?? fresh);
  const settle = (p: Promise<Spend>) => p.then((r) => { value = last = r; }, () => { last = null; value = p; });
  settle(fresh);
  return { get value() { return value; }, month, retry() { const p = load(); value = p; settle(p); } };
}

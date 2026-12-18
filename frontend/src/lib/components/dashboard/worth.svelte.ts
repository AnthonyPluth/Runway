import { api } from "$lib/api";
import type { NetWorth } from "$lib/components/networth/types";

export type Worth = { readonly value: Promise<NetWorth> | NetWorth; retry: () => void };

// What was last on screen, drawn at once when the Dashboard is drawn afresh (after a change) until the new numbers arrive.
// A failed load clears it, so old numbers are never left looking current.
let last: NetWorth | null = null;

/** One request for the Dashboard's Net worth and Accounts cards, which share it. Call it while a component is set up. */
export function worth(): Worth {
  const load = () => api<NetWorth>("/api/networth");
  const fresh = load();
  let value = $state.raw<Promise<NetWorth> | NetWorth>(last ?? fresh);
  const settle = (p: Promise<NetWorth>) => p.then((r) => { value = last = r; }, () => { last = null; value = p; });
  settle(fresh);
  return { get value() { return value; }, retry() { const p = load(); value = p; settle(p); } };
}

/** For tests: forget what was last on screen. */
export const forgetWorth = () => { last = null; };

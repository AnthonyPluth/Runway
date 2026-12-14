import { fmt } from "$lib/format";

// "Balance as of today, 7:02 AM, including −$375.00 pending": the balance is the bank's plus what's pending.
export function balanceNote(asOf: string | undefined, pending: number): string {
  if (Math.abs(pending) < 0.005) return asOf ?? "";
  const p = `${pending < 0 ? "−" : ""}${fmt(Math.abs(pending))} pending`;
  return asOf ? `${asOf}, including ${p}` : `Including ${p}`;
}

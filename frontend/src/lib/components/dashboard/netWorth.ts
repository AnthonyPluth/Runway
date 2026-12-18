// The Dashboard's Net worth card: its range, the change over it and the days its chart shows, worked out exactly as the Net
// worth page does (pages/NetWorth.svelte) from the same reply, GET /api/networth. The API has a change for 30 days, 90 days
// and a year; a range with no change (no snapshot that old yet) isn't offered, and the chosen one falls back to the first
// that has one.
import { pct } from "$lib/components/investments/numbers";
import type { NetWorth } from "$lib/components/networth/types";
import { fmtDate } from "$lib/format";

export type RangeKey = "30d" | "90d" | "1y";
/** Key, button label, the words after "over", and its length in days. */
export const NW_RANGES: readonly (readonly [RangeKey, string, string, number])[] = [
  ["30d", "1M", "1 month", 30], ["90d", "3M", "3 months", 90], ["1y", "1Y", "1 year", 365],
];
const range = (k: RangeKey) => NW_RANGES.find(([key]) => key === k)!;

/** The range on show: the one picked if it has a change, else the first that does. */
export const shownRange = (d: NetWorth, picked: RangeKey): RangeKey =>
  d.change[picked] != null ? picked : NW_RANGES.find(([k]) => d.change[k] != null)?.[0] ?? picked;

/** The ranges that have a change, as the range buttons' labels. */
export const rangeOptions = (d: NetWorth): { key: RangeKey; label: string }[] =>
  NW_RANGES.filter(([k]) => d.change[k] != null).map(([key, label]) => ({ key, label }));

/** The change over the range, as a share of where it started ("+2.9%": none when it started at or below zero), and what
 *  it's over: "1 year", or "since Mar 3" when the snapshot it's measured from is more than a few days older than the range
 *  (snapshots are only saved on days Runway is opened). Null when the range has no change. */
export function changeOver(d: NetWorth, k: RangeKey): { change: number; share: string | null; over: string } | null {
  const change = d.change[k];
  if (change == null) return null;
  const share = d.net - change > 0 ? pct(change / (d.net - change)) : null;
  const s = d.change_since?.[k];
  if (s) {
    const span = Math.round((Date.parse(`${d.today}T00:00:00Z`) - Date.parse(`${s}T00:00:00Z`)) / 864e5);
    if (span - range(k)[3] > 3) {
      const date = fmtDate(s, s.slice(0, 4) === d.today.slice(0, 4) ? { month: "short", day: "numeric" } : { month: "short", day: "numeric", year: "numeric" });
      return { change, share, over: `since ${date}` };
    }
  }
  return { change, share, over: `over ${range(k)[2]}` };
}

/** The history the chart shows: from the snapshot the change is measured from (or the range's first day), so the line and
 *  the figure above it cover the same days; all of it when that leaves fewer than two points. */
export function points(d: NetWorth, k: RangeKey): NetWorth["history"] {
  const from = new Date(`${d.today}T00:00:00Z`);
  from.setUTCDate(from.getUTCDate() - range(k)[3]);
  const cutoff = d.change_since?.[k] ?? from.toISOString().slice(0, 10);
  const inRange = d.history.filter((h) => h.date >= cutoff);
  return inRange.length >= 2 ? inRange : d.history;
}

/** A date for each point of the line: `points` always carry the year ("Sep 30, 2026", read out), and `tags` (beside the
 * value) drop it only when the whole line sits in the server's current year, so a line that crosses years never shows two
 * different days as the same "Dec 17". */
export function readoutDates(dates: string[], today: string): { points: string[]; tags: string[] } {
  const full = (s: string) => fmtDate(s, { month: "short", day: "numeric", year: "numeric" });
  const short = (s: string) => fmtDate(s, { month: "short", day: "numeric" });
  const oneYear = dates.length > 0 && dates.every((s) => s.slice(0, 4) === today.slice(0, 4));
  return { points: dates.map(full), tags: dates.map(oneYear ? short : full) };
}

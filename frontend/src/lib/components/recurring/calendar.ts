// Recurring's month calendar and its Next 30 days: which days the month has, week by week, and what goes out of cash in
// it. The events are the Dashboard's Coming up (comingUp), cut at a day; nothing here picks events of its own.
import type { ForecastEvent } from "$lib/types";
import { isoDay, parseDate } from "$lib/format";

/** The day `n` days after `day` (YYYY-MM-DD), by the calendar (a daylight-saving change is still one day). */
export const addDays = (day: string, n: number): string => {
  const d = parseDate(day);
  return isoDay(new Date(d.getFullYear(), d.getMonth(), d.getDate() + n));
};

/** The last day of a month ("2026-06" → "2026-06-30"). */
export const monthEnd = (month: string): string => {
  const [y, m] = month.split("-").map(Number);
  return isoDay(new Date(y, m, 0));
};

/** The month's days in weeks from Monday to Sunday, as YYYY-MM-DD; the days before the 1st and after the last are null. */
export function monthWeeks(month: string): (string | null)[][] {
  const [y, m] = month.split("-").map(Number);
  const last = new Date(y, m, 0).getDate();
  const lead = (new Date(y, m - 1, 1).getDay() + 6) % 7;   // Monday 0 … Sunday 6
  const cells: (string | null)[] = [...Array(lead).fill(null), ...Array.from({ length: last }, (_, i) => isoDay(new Date(y, m - 1, i + 1)))];
  while (cells.length % 7) cells.push(null);
  return Array.from({ length: cells.length / 7 }, (_, w) => cells.slice(w * 7, w * 7 + 7));
}

/** Whether an event takes money out of cash on its day. An annual fee is a charge on its card, paid with the card's
 *  statement (which is its own event, and includes it), so it isn't counted again. */
export const goesOut = (e: ForecastEvent) => e.kind !== "fee" && Math.round(e.amount * 100) < 0;

/** What the events take out of cash, in whole cents (a positive number: the header says "out"). */
export const outCents = (events: ForecastEvent[]): number => events.filter(goesOut).reduce((sum, e) => sum - Math.round(e.amount * 100), 0);

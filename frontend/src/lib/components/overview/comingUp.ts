// What's coming up, for Overview's list and Transactions' Upcoming: the forecast's events and churning cards' annual
// fees (charges on cards, which reach cash through the card's statement payment), by date and then amount, as the
// forecast orders its events. With `charges`, the recurring charges on cards too (Transactions, which lists every
// account's: a budget's link shows what's still coming in it there); Overview's list stays what reaches cash. With
// `until` (YYYY-MM-DD), only what comes on or before that day (Recurring's Next 30 days and its month): the same list,
// cut short, so the two pages can't disagree about what's coming.
import type { ForecastEvent, Overview } from "$lib/types";

export const comingUp = (fc: Pick<Overview, "events" | "fees" | "charges">, { charges = false, until }: { charges?: boolean; until?: string } = {}): ForecastEvent[] => {
  const all = [...fc.events, ...(fc.fees ?? []), ...(charges ? fc.charges ?? [] : [])].sort((a, b) => a.date.localeCompare(b.date) || a.amount - b.amount);
  return until === undefined ? all : all.filter((e) => e.date <= until);
};

/** The biggest payment on the forecast's lowest day: the one that takes the balance there (Coming up's "Lowest point"). */
export const lowestEvent = (fc: Pick<Overview, "events" | "low">): ForecastEvent | null =>
  fc.low ? fc.events.filter((e) => e.date === fc.low!.date && e.amount < 0).sort((a, b) => a.amount - b.amount)[0] ?? null : null;

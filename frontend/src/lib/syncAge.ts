// How old the last good sync is, and when that's old enough to call the bank data out of date: the header's sync pill
// (lib/nav.svelte.ts) and Needs attention say it the same way.

/** After this long without a good sync, the data is called out as old (a day, and some slack for a late sync). */
const STALE_HOURS = 26;

/** Whole calendar days (in the browser's time zone) from `t` to `now`. */
export const calendarDaysBetween = (t: Date, now: Date) =>
  Math.round((new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
    - new Date(t.getFullYear(), t.getMonth(), t.getDate()).getTime()) / 864e5);

/** "Updated yesterday" or "Updated 3 days ago" once the last good sync (`t`) is older than the limit; null while it isn't. */
export function staleSince(t: Date, now: Date): string | null {
  if ((now.getTime() - t.getTime()) / 36e5 <= STALE_HOURS) return null;
  const ago = calendarDaysBetween(t, now);
  return ago <= 1 ? "Updated yesterday" : `Updated ${ago} days ago`;
}

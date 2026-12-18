// A transaction's details have an address of their own: #transactions/<id> from the list, #transactions/review/<id>
// from To review (the filters stay in the query). On a phone they're a page in the list's place, and Back (the browser's,
// or the header's arrow) returns to the list as it was, scrolled where it was; on a computer they're a panel beside it.
import { route } from "$lib/app.svelte";

// Whether the details' address was a step this page added (so closing them is a step back), and where the list was
// scrolled when they opened.
const opened = { pushed: false, scroll: 0 };

const onPage = () => route.page === "transactions" || route.page === "review";
const list = () => (route.page === "review" ? "transactions/review" : "transactions");
const query = () => (route.query ? `?${route.query}` : "");

/** The transaction whose details are open, by id ("" when none are). */
export function detailId(): string {
  if (!onPage() || !route.sub) return "";
  try { return decodeURIComponent(route.sub); } catch { return route.sub; }
}

/** The list's own address, with its filters: where the details close to. */
export const listHref = (): string => `#${list()}${query()}`;

/** Open a transaction's details. Another one's already open (the panel): it takes their place, with no new step for Back. */
export function openDetail(id: string): void {
  const to = `#${list()}/${encodeURIComponent(id)}${query()}`;
  if (route.sub) { location.replace(to); return; }
  opened.pushed = true;
  opened.scroll = window.scrollY;
  location.hash = to;
}

/** Close the details: a step back when opening them was one (so Forward opens them again), else to the list. */
export function closeDetail(): void {
  if (!detailId()) return;
  if (opened.pushed) { opened.pushed = false; history.back(); return; }
  location.replace(listHref());
}

/** The details have closed (by any way, the browser's Back too): where the list was scrolled when they opened. */
export function detailClosed(): number {
  opened.pushed = false;
  return opened.scroll;
}

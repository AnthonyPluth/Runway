// An order's own page, opened from Recent orders in Settings, has an address of its own: #setup/services?order=<id>. On
// a phone it takes Settings' place, and Back (the browser's, or the header's arrow) returns to Recent orders as it was,
// scrolled where it was; on a computer or tablet it's a sheet over it (OrderPage.svelte).
import { route } from "$lib/app.svelte";

// Whether the order's address was a step this page added (so closing it is a step back), and where Settings was
// scrolled when it opened.
const opened = { pushed: false, scroll: 0 };
const LIST = "#setup/services";

/** Counts the changes made on an order's page, so Recent orders counts its matches again. */
export const orderChanges = $state({ count: 0 });
export const orderChanged = () => { orderChanges.count++; };

/** The order whose page is open, by id ("" when none is). */
export function orderId(): string {
  if (route.page !== "setup" || route.sub !== "services") return "";
  return new URLSearchParams(route.query).get("order") ?? "";
}

export function openOrder(id: string): void {
  opened.pushed = true;
  opened.scroll = window.scrollY;
  location.hash = `${LIST}?order=${encodeURIComponent(id)}`;
}

/** Close the order's page: a step back when opening it was one, else (a link to it) to Settings. */
export function closeOrder(): void {
  if (!orderId()) return;
  const back = opened.pushed;
  opened.pushed = false;
  if (back) history.back(); else location.replace(LIST);
}

/** The page has closed (by any way, the browser's Back too): where Settings was scrolled when it opened. */
export function orderClosed(): number {
  opened.pushed = false;
  return opened.scroll;
}

// What the app's shell has open: the phone's More sheet, Needs attention (a sheet on a phone, a drawer on a computer),
// Which card? and Add a transaction. One of them at a time; closing one gives focus back to the control that opened it.
import { act } from "$lib/act";
import { api } from "$lib/api";
import { app, overviewMemory } from "$lib/app.svelte";
import { setupReview } from "$lib/components/overview/forecastSheet.svelte";
import type { Overview } from "$lib/types";
import { undoable } from "$lib/undo";
import { attentionCount, attentionRows, DISMISSED_MAX, type AttentionRow } from "$lib/components/overview/attention";

export type ShellSheet = "" | "more" | "attention" | "which" | "add";
export const shell = $state({ open: "" as ShellSheet });

// The control that opened the sheet, given focus again when it closes (More's Needs attention row hands its own opener on).
let opener: HTMLElement | null = null;

/** Open `sheet`, remembering the control focused now (or `from`) to give focus back to. */
export function openSheet(sheet: Exclude<ShellSheet, "">, from?: HTMLElement | null): void {
  const was = shell.open;
  if (!was || !opener) opener = from ?? (document.activeElement instanceof HTMLElement ? document.activeElement : null);
  shell.open = sheet;
}

/** Close whatever is open. */
export function closeSheet(): void { shell.open = ""; }

/** For a sheet's onCloseAutoFocus: focus the opener, unless another shell sheet took over or a page change closed it. */
export function returnFocus(e: Event, leaving = false): void {
  e.preventDefault();
  if (shell.open) return;
  const el = opener;
  opener = null;
  if (!leaving && el?.isConnected) setTimeout(() => el.focus(), 0);
}

// ------------------------------------------------------------------------------------------ Needs attention
// What needs attention comes from the forecast (attention.ts), loaded here once for the whole shell, so the header's
// pill, the sheet, the drawer and the Dashboard read one count. Put away by its message (overview_warnings_dismissed),
// like the Dashboard's alerts, which read the same list from here.
export const attention = $state({
  fc: null as Overview | null,
  dismissed: [] as string[],
  error: null as Error | null,   // the last load's failure; with a forecast up, that forecast is out of date until one arrives
  loading: false,
});
let seenVersion = -1;
let seq = 0;
// Bumped by each put-away or bring-back that saves, so a load that started before one doesn't put the old list back.
let edits = 0;

/** Load what needs attention, once for each version of the data (`force`: again now, Try again). */
export function loadAttention(force = false): void {
  if (!app.state || (!force && seenVersion === app.version)) return;
  seenVersion = app.version;
  const n = ++seq, e = edits, days = overviewMemory.horizon ?? app.state.horizon_days ?? 90;
  if (!attention.fc) attention.error = null;   // a forecast on screen stays marked out of date until a fresh one arrives
  attention.loading = true;
  api<Overview>(`/api/overview?days=${days}`, { keep: true }).then(
    (fc) => {
      if (n !== seq) return;
      attention.loading = false;
      // Only a forecast: anything else (a reply cut short) would take the header down with it, so it counts as a failure.
      if (!Array.isArray(fc?.accounts)) { attention.error = new Error("Runway sent back something unexpected."); return; }
      attention.fc = fc; attention.error = null;
      if (e === edits) attention.dismissed = fc.dismissed_warnings ?? [];
    },
    (e: Error) => { if (n !== seq) return; attention.loading = false; attention.error = e; });
}

/** Whether what's shown is from before a load that failed (the header and the drawer say so, and offer Try again). */
export const attentionStale = (): boolean => !!attention.fc && !!attention.error;

/** Forget what was loaded (tests: each starts from nothing). */
export function resetAttention(): void {
  attention.fc = null; attention.dismissed = []; attention.error = null; attention.loading = false; seenVersion = -1; seq++;
  queue = Promise.resolve();
  shell.open = ""; opener = null;
}

/** Use a forecast the Dashboard loaded (the same data), so nothing is asked twice and both say the same. A load of the
 *  shell's still on its way is older, so its answer is dropped rather than put over this one. */
export function useForecast(fc: Overview): void {
  seq++;
  attention.fc = fc;
  attention.dismissed = fc.dismissed_warnings ?? [];
  attention.error = null; attention.loading = false;
  seenVersion = app.version;
}

/** Every row, put-away ones marked `held`. */
export const currentRows = (): AttentionRow[] =>
  attention.fc ? attentionRows(attention.fc, app.state, attention.dismissed, new Date(), setupReview.open) : [];
/** How many things need attention (null until known). */
export const currentCount = (): number | null => (attention.fc ? attentionCount(currentRows()) : null);

const remember = (list: string[]) => api("/api/settings", { method: "POST", body: { overview_warnings_dismissed: list } });
// Each save replaces the whole list, so they run one at a time, each from the list the one before saved.
let queue: Promise<unknown> = Promise.resolve();
function serial<T>(job: () => Promise<T>): Promise<T> {
  const run = queue.then(job, job);
  queue = run.catch(() => { /* a failure is the caller's to show; the next job runs regardless */ });
  return run;
}

/** Put away a row by its message (with Undo). The oldest go first, so the server's limit never turns it down; one
 *  that didn't save stays up, and says why. */
export async function putAway(key: string): Promise<void> {
  let evicted: string[] = [];   // Undo puts these back too
  const saved = await act(() => serial(async () => {
    const all = [...attention.dismissed.filter((m) => m !== key), key];
    const next = all.slice(-DISMISSED_MAX);
    await remember(next);
    evicted = all.slice(0, all.length - next.length);
    attention.dismissed = next; edits++;
  }));
  if (saved) undoable("Alert dismissed", () => bringBack(key, evicted));
}

/** Bring a put-away row back (and, from Undo, any the put-away pushed out). Throws when it doesn't save. */
export function bringBack(key: string, evicted: string[] = []): Promise<void> {
  return serial(async () => {
    const next = [...evicted, ...attention.dismissed.filter((m) => m !== key)];
    await remember(next);
    attention.dismissed = next; edits++;
  });
}

// What Needs attention lists (AttentionPage: the shell's sheet and drawer, and #dashboard/attention), as rows in its sections: the forecast's account,
// the bank connections, the forecast's warnings about cards and big payments, recurring payments that didn't show up,
// and getting started. Rows are put away the way the Overview's alerts are, by a message saved in
// overview_warnings_dismissed: a row stays put away while it reads the same, so a new problem shows again.
import { lateBy } from "$lib/components/recurring/schedule";
import { fmtDate, plural } from "$lib/format";
import { staleSince } from "$lib/syncAge";
import type { AppState, Missed, Overview } from "$lib/types";

export type Section = "Forecast" | "Connections" | "Cards" | "Recurring" | "Setup";
/** The page's sections in order; the setup row comes last, in a list of its own. */
export const SECTIONS: Section[] = ["Forecast", "Connections", "Cards", "Recurring", "Setup"];

export interface AttentionRow {
  /** Unique on the page. */
  key: string;
  section: Section;
  title: string;
  sub: string;
  /** Where it's put right ("" for the setup row, which opens the checklist on the page). */
  href: string;
  /** It leaves something out of the forecast (`headline` and `why` say what, for a forecast warning). */
  forecast: boolean;
  /** What putting it away saves (null: it can't be put away). The setup row's is SETUP_KEY: it's put away as the
   *  checklist is (setup_dismissed), not in the list. */
  dismiss: string | null;
  /** Put away. */
  held: boolean;
  headline?: string;
  why?: string;
}

export const SETUP_KEY = "setup";
/** The most messages the server keeps put away (the oldest go first), and the longest it takes. */
export const DISMISSED_MAX = 50;
export const MESSAGE_MAX = 400;
/** The rows shown before "Show N more" (the setup row is always shown besides). */
export const SHOWN = 7;

const SYNC_HREF = "#accounts/connections";
const cap = (message: string) => message.slice(0, MESSAGE_MAX);

/** Steps of getting started done, of four. */
export const setupDone = (s: NonNullable<AppState["setup"]>) => [s.bank, s.primary, s.recurring, s.budgets].filter(Boolean).length;

/** A bank's message: "Chase: the login expired" is the bank and what it said; one without ": " is all message. */
function bankMessage(message: string): { title: string; sub: string } {
  const i = message.indexOf(": ");
  return i > 0 ? { title: message.slice(0, i), sub: message.slice(i + 2) } : { title: "A bank connection", sub: message };
}

/** One row per recurring item with missed payments (`missed` is newest first): how late the one is, or how many since
 *  the oldest. Put away until it misses again. */
function missedRows(missed: Missed[], today: string): Omit<AttentionRow, "held">[] {
  const items = new Map<string | number, Missed[]>();
  for (const m of missed) items.set(m.recurring_id ?? m.key, [...(items.get(m.recurring_id ?? m.key) ?? []), m]);
  return [...items.entries()].map(([id, ms]) => {
    const dates = ms.map((m) => m.date).sort();
    const sub = ms.length === 1 ? `${lateBy(dates[0], today)} · expected ${fmtDate(dates[0])}` : `${ms.length} missed since ${fmtDate(dates[0])}`;
    return { key: `missed:${id}`, section: "Recurring", title: ms[0].name, sub, href: ms[0].recurring_id != null ? `#recurring?item=${id}` : "#recurring",
      forecast: false, dismiss: `missed:${id}:${dates[dates.length - 1]}` };
  });
}

/**
 * Everything that needs attention, in the page's section order. `dismissed`: the messages put away
 * (overview_warnings_dismissed); `today`: now, for how old the last sync is. The setup row is there while a bank is
 * connected and the checklist isn't put away, or its review was brought back (`reviewOpen`).
 */
export function attentionRows(fc: Overview, state: AppState | null, dismissed: string[], today: Date, reviewOpen = false): AttentionRow[] {
  const rows: Omit<AttentionRow, "held">[] = [];
  if (!fc.accounts.length)
    rows.push({ key: "no-account", section: "Forecast", title: "No account to forecast yet", sub: "Choose your forecast account",
      href: "#dashboard?forecast", forecast: true, dismiss: null });
  if (state?.last_log && !state.last_log.ok) {
    const why = state.last_log.message ?? "";
    rows.push({ key: "sync-failed", section: "Connections", title: "Last sync failed", sub: why, href: SYNC_HREF, forecast: false,
      dismiss: cap(why || "Last sync failed") });
  }
  const stale = state?.last_sync_ok ? staleSince(new Date(state.last_sync_ok), today) : null;
  if (stale)
    rows.push({ key: "sync-stale", section: "Connections", title: "Bank data is out of date", sub: stale, href: SYNC_HREF,
      forecast: false, dismiss: stale });
  [...new Set(state?.sync_warnings ?? [])].forEach((message, i) =>
    rows.push({ key: `sync:${i}`, section: "Connections", ...bankMessage(message), href: SYNC_HREF, forecast: false, dismiss: cap(message) }));
  fc.warning_links.forEach((w, i) =>
    rows.push({ key: `warning:${i}`, section: w.group === "recurring" ? "Recurring" : "Cards", title: w.subject ?? w.text,
      sub: w.short ?? "", href: w.href, forecast: !!w.forecast, dismiss: cap(w.text),
      ...(w.forecast ? { headline: w.headline, why: w.why } : {}) }));
  rows.push(...missedRows(fc.missed ?? [], fc.today));
  const setup = state?.setup;
  if (state?.connected && setup && (!setup.dismissed || reviewOpen)) {
    const done = setupDone(setup);
    rows.push({ key: SETUP_KEY, section: "Setup", ...(done === 4 ? { title: "Setup is done", sub: "Review your forecast" }
      : { title: "Finish setting up", sub: `${done} of 4 done` }), href: "", forecast: false, dismiss: SETUP_KEY });
  }
  const gone = new Set(dismissed);
  return rows.map((r) => ({ ...r, held: r.section !== "Setup" && r.dismiss !== null && gone.has(r.dismiss) }))
    .sort((a, b) => SECTIONS.indexOf(a.section) - SECTIONS.indexOf(b.section));
}

/** The rows the page lists, in order: those not put away (the put-away ones too with `held`), the first SHOWN of
 *  them unless `all`, and the setup row besides; `more` is how many the cut leaves for "Show N more". */
export function listed(rows: AttentionRow[], { all = false, held = false } = {}): { rows: AttentionRow[]; more: number } {
  const list = rows.filter((r) => r.section !== "Setup" && (held || !r.held));
  const shown = all ? list : list.slice(0, SHOWN);
  return { rows: [...shown, ...rows.filter((r) => r.section === "Setup")], more: list.length - shown.length };
}

/** How many things need attention: the rows not put away, the setup row included. */
export const attentionCount = (rows: AttentionRow[]) => rows.filter((r) => !r.held).length;

/** "3 things need attention", "1 thing needs attention". */
export const countLabel = (n: number) => `${plural(n, "thing")} ${n === 1 ? "needs" : "need"} attention`;

// Where you can go (the sidebar on a computer, the tab bar and More on a phone), and what they say about you and syncing.
import { api, forgetReplies } from "./api";
import { route } from "./app.svelte";
import { isoDay, parseDate, relDay } from "./format";
import { calendarDaysBetween, staleSince } from "./syncAge";
import type { AppState } from "./types";
import ChartColumn from "@lucide/svelte/icons/chart-column";
import ChartPie from "@lucide/svelte/icons/chart-pie";
import CreditCard from "@lucide/svelte/icons/credit-card";
import Flag from "@lucide/svelte/icons/flag";
import House from "@lucide/svelte/icons/house";
import Landmark from "@lucide/svelte/icons/landmark";
import Repeat from "@lucide/svelte/icons/repeat";
import List from "@lucide/svelte/icons/list";
import Settings from "@lucide/svelte/icons/settings";
import TrendingUp from "@lucide/svelte/icons/trending-up";
import { act } from "./act";
import { forgetDevice } from "./legacyCache";
import { clearCache } from "./swr";

/** `sub`: the line under its name in the phone's More sheet. */
export interface NavItem { page: string; label: string; icon: typeof House; sub?: string }

/** A run of pages; the sidebar names a group that has a label (Tools). */
export interface NavGroup { label: string; items: NavItem[] }

const DASHBOARD: NavItem = { page: "dashboard", label: "Dashboard", icon: House };
const ACCOUNTS: NavItem = { page: "accounts", label: "Accounts", icon: Landmark };
const TRANSACTIONS: NavItem = { page: "transactions", label: "Transactions", icon: List };
const CASHFLOW: NavItem = { page: "cashflow", label: "Cash Flow", icon: ChartColumn };
const BUDGET: NavItem = { page: "budget", label: "Budget", icon: ChartPie };
const RECURRING: NavItem = { page: "recurring", label: "Recurring", icon: Repeat };
const INVESTMENTS: NavItem = { page: "investments", label: "Investments", icon: TrendingUp };
const PLAN: NavItem = { page: "plan", label: "Plan", icon: Flag, sub: "Retirement, goals" };
const CARDS: NavItem = { page: "cards", label: "Cards & rewards", icon: CreditCard, sub: "Churning, best card, tasks" };
const SETTINGS: NavItem = { page: "setup", label: "Settings", icon: Settings, sub: "Categories, rules, receipts, notifications, data" };

/** The sidebar's pages, in order. */
export const MAIN_NAV: NavGroup = { label: "", items: [DASHBOARD, ACCOUNTS, TRANSACTIONS, CASHFLOW, BUDGET, RECURRING, INVESTMENTS, PLAN] };
/** Under the sidebar's Tools label. */
export const TOOLS_NAV: NavGroup = { label: "Tools", items: [CARDS, SETTINGS] };
/** The phone's tab bar, before More. */
export const PHONE_TABS: NavItem[] = [DASHBOARD, ACCOUNTS, TRANSACTIONS, CASHFLOW];
/** The phone's More sheet, under Needs attention. */
export const MORE_NAV: NavItem[] = [BUDGET, RECURRING, INVESTMENTS, PLAN, CARDS, SETTINGS];

/** The nav item to light up: To review is a tab of Transactions. */
export const currentPage = () => (route.page === "review" ? "transactions" : route.page);

/** The page's title, as the top bar and the phone's header show it. */
export const pageTitle = (page = currentPage()) =>
  [...MAIN_NAV.items, ...TOOLS_NAV.items].find((x) => x.page === page)?.label ?? "Dashboard";

export const signedInUser = (s: AppState | null) => (s?.user && !s.user.local ? s.user : null);

type SyncTone = "" | "busy" | "warn" | "bad";
/** The sync line: its text and tone, a visible second line (`detail`), the full story on hover (`title`), and where to
 * go about a problem (`href`, only when there is one). */
interface SyncStatus { text: string; tone: SyncTone; title: string; detail: string; href: string }

const FIX = "#accounts/connections";
const time = (t: Date) => t.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
const day = (t: Date) => t.toLocaleDateString("en-US", { month: "short", day: "numeric" });

/** The dot beside the sync line, by tone: grey while all is well, as the design has it. */
export const syncDot = (tone: SyncTone) =>
  ({ "": "bg-ink-3", busy: "animate-pulse motion-reduce:animate-none bg-muted-foreground", warn: "bg-warning", bad: "bg-destructive" })[tone];

/** How fresh the data is; sync runs on its own (daily, and when you open Runway). A sync that worked can still leave a
 * bank needing you (an expired login), and a good sync days ago isn't "up to date": both show amber. */
export function syncStatus(s: AppState | null, now: Date = new Date()): SyncStatus {
  const none = { title: "", detail: "", href: "" };
  if (!s) return { text: "", tone: "", ...none };
  if (s.syncing) return { text: "Syncing…", tone: "busy", ...none };
  if (s.last_log && !s.last_log.ok) {
    const why = s.last_log.message ?? "";
    return { text: "Last sync failed", tone: "bad", title: why, detail: why, href: FIX };
  }
  if (s.last_sync_ok) {
    const t = new Date(s.last_sync_ok), warnings = s.sync_warnings ?? [];
    const when = `Last synced ${day(t)}, ${time(t)}`;
    const title = [when, ...warnings].join("\n"), detail = warnings.join("; ");
    const stale = staleSince(t, now);
    if (stale) return { text: stale, tone: "warn", title, detail, href: FIX };
    if (warnings.length)
      return { text: `Synced · ${warnings.length} ${warnings.length === 1 ? "bank needs" : "banks need"} attention`, tone: "warn", title, detail, href: FIX };
    return { text: "Synced " + (calendarDaysBetween(t, now) === 0 ? time(t) : day(t)), tone: "", title: when, detail: "", href: "" };
  }
  return s.connected ? { text: "Not synced yet", tone: "busy", ...none } : { text: "Bank not connected", tone: "bad", ...none, href: FIX };
}

/** The Overview's "Balance as of": the newest day among the balances (with the sync's time when it synced that day),
 * `stale` once it's from before yesterday. Null when no account says. */
export function balanceAsOf(dates: (string | null | undefined)[], today: string, lastSync?: string | null): { text: string; stale: boolean } | null {
  const newest = dates.filter((d): d is string => !!d).sort().pop();
  if (!newest) return null;
  const d = newest > today ? today : newest, synced = lastSync ? new Date(lastSync) : null, t = parseDate(today);
  const at = synced && isoDay(synced) === d ? `, ${time(synced)}` : "";
  return { text: `Balance as of ${relDay(d, today)}${at}`, stale: d < isoDay(new Date(t.getFullYear(), t.getMonth(), t.getDate() - 1)) };
}

/** Signing out is a POST (so no other site can sign you out with a link); then on to the provider's sign-out page. The
 *  replies kept in memory end with the sign-in. */
export async function signOut(e: Event): Promise<void> {
  e.preventDefault();
  await act(async () => {
    const r = await api<{ redirect?: string }>("/auth/logout", { method: "POST" });
    clearCache(); forgetReplies();   // both kept copies of replies (lib/swr.ts, lib/api.ts's ETag ones)
    // What the removed app lock left on the device (lib/legacyCache.ts): deleted before leaving the page, or at most a
    // second's wait, since leaving can cut it short.
    await Promise.race([forgetDevice(), new Promise((done) => setTimeout(done, 1000))]);
    location.href = r.redirect || "/auth/signed-out";
  });
}

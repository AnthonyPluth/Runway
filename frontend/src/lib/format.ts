// Money and date formatting, the same as the classic app's.

const money = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
const money0 = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
export const fmt = (n: number | null | undefined) => money.format(n ?? 0);
export const fmt0 = (n: number | null | undefined) => money0.format(n ?? 0);
/** A forecast's low: whole dollars rounded down when it's $0 or more, so "stays above $4,820" holds for a $4,820.55
 * low (never "$4,821"); a negative low to the cent, as rounding it either way would misstate how far it dips. */
export const fmt0Down = (n: number | null | undefined) => (n ?? 0) < 0 ? fmt(n) : money0.format(Math.floor(n ?? 0));

/** A signed amount: "+$1,234.56" for money in, "−$1,234.56" (a real minus) for money out, "$0.00" for what rounds to nothing. */
export function fmtSigned(n: number | null | undefined): string {
  const c = Math.round((n ?? 0) * 100) / 100;
  return c === 0 ? fmt(0) : (c > 0 ? "+" : "−") + fmt(Math.abs(c));
}
/** {@link fmtSigned} in whole dollars: "+$1,235", "−$40", "$0". */
export function fmtSigned0(n: number | null | undefined): string {
  const c = Math.round(n ?? 0);
  return c === 0 ? fmt0(0) : (c > 0 ? "+" : "−") + fmt0(Math.abs(c));
}

/** "$1.2k", "−$350" for chart axes. */
export function shortMoney(v: number): string {
  const a = Math.abs(v);
  const s = a >= 1e6 ? (a / 1e6).toFixed(1).replace(/\.0$/, "") + "M"
    : a >= 1e3 ? (a / 1e3).toFixed(a >= 1e4 ? 0 : 1).replace(/\.0$/, "") + "k" : a.toFixed(0);
  return (v < 0 ? "−$" : "$") + s;
}

/** A YYYY-MM-DD date as a local Date (never UTC, which in the evening is already tomorrow). */
export function parseDate(s: string): Date {
  const [y, m, d] = s.slice(0, 10).split("-").map(Number);
  return new Date(y, m - 1, d);
}
export const isoDay = (d: Date = new Date()) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

/** Whole calendar days from `from` to `to` (YYYY-MM-DD each); negative when `to` is earlier. Rounded, so a daylight-saving change's 23 or 25 hours is still one day. */
export const daysBetween = (from: string, to: string) =>
  Math.round((parseDate(to).getTime() - parseDate(from).getTime()) / 864e5);

// Dates never break across lines ("Oct" at the end of one line, "30" on the next): spaces become non-breaking.
export const fmtDate = (s: string, opts: Intl.DateTimeFormatOptions = { month: "short", day: "numeric" }) =>
  parseDate(s).toLocaleDateString("en-US", opts).replace(/ /g, " ");
export const fmtDow = (s: string) => fmtDate(s, { weekday: "short", month: "short", day: "numeric" });
/** Keep a short phrase on one line. */
export const nb = (s: string) => s.replace(/ /g, " ");

/** "today", "tomorrow", "Monday" (within a week) or "Oct 12". */
export function relDay(s: string, today: string): string {
  const days = daysBetween(today, s);
  if (days === 0) return "today";
  if (days === 1) return "tomorrow";
  if (days > 1 && days < 7) return parseDate(s).toLocaleDateString("en-US", { weekday: "long" });
  return fmtDate(s);
}

export const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

/** A share (0–1) as a whole percentage that never rounds a real amount to "0%" or "100%": 0.003 → "<1%", 0.997 → ">99%".
 * A negative share (a savings rate when more went out than came in) keeps a real minus: −0.12 → "−12%". */
export function pct(share: number): string {
  if (share < 0) return `−${pct(-share)}`;
  if (share === 0) return "0%";
  if (share < 0.005) return "<1%";
  if (share >= 0.995 && share < 1) return ">99%";
  return `${Math.round(share * 100)}%`;
}
/** A change as a fraction (0.12 = up 12%) as a signed whole percentage: "+12%", "−87%", "0%" for what rounds to nothing. */
export function pctSigned(delta: number): string {
  const p = Math.round(Math.abs(delta) * 100);
  return p === 0 ? "0%" : `${delta > 0 ? "+" : "−"}${p}%`;
}
/** A share (0–1) as a progress bar's CSS width, clamped to 0–100% and rounded to a tenth ("33.3%", "100%"). No share is an empty bar. */
export function barWidth(share: number | null | undefined): string {
  const p = share == null || Number.isNaN(share) ? 0 : Math.min(100, Math.max(0, share * 100));
  return `${Math.round(p * 10) / 10}%`;
}

/** "2026-09" → "September 2026". */
export function monthLabel(m: string): string {
  const [y, mo] = m.split("-").map(Number);
  return new Date(y, mo - 1, 1).toLocaleDateString("en-US", { month: "long", year: "numeric" });
}
/** "2026-09" → "Sep" (or "Sep 2026"). */
export function monthShort(m: string, withYear = false): string {
  const [y, mo] = m.split("-").map(Number);
  return new Date(y, mo - 1, 1).toLocaleDateString("en-US", withYear ? { month: "short", year: "numeric" } : { month: "short" });
}
/** This month as YYYY-MM. */
export const thisMonth = () => isoDay().slice(0, 7);

/** A server timestamp as a Date: ISO (with its UTC offset, or without one for local time), or "2026-09-28 17:54:18" in UTC. */
export const serverTime = (s: string) => new Date(s.includes("T") ? s : s.replace(" ", "T") + "Z");
/** "Sep 28, 5:54 PM": a moment, in this browser's time zone. */
export const fmtDateTime = (d: Date) => d.toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });

/** A server timestamp ("2026-09-28 17:54:18" in UTC, or ISO) as "just now", "5 minutes ago", "3 hours ago" or a date. */
export function relTime(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = serverTime(iso);
  const s = (Date.now() - d.getTime()) / 1000;
  if (s < 90) return "just now";
  if (s < 5400) return `${Math.round(s / 60)} minutes ago`;
  if (s < 129600) return `${Math.round(s / 3600)} hours ago`;
  return fmtDate(isoDay(d), { month: "short", day: "numeric", year: "numeric" });
}

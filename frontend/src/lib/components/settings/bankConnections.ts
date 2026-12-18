// Accounts › Connections' "Bank connections": one row per connection, each with the accounts it brings in. A Plaid
// connection is one login at one bank (GET /api/plaid/status's items), so two people's logins at the same bank are two
// rows, told apart by their accounts. SimpleFIN is one link to SimpleFIN Bridge that brings in many banks: each bank
// (an account's `org`) is a row of its own. An account belongs to the connection its transactions come from: Plaid's
// when Plaid made it ("pl:…") or it was switched to Plaid, else SimpleFIN's. One that no connection brings in any more
// (its Plaid connection was removed, SimpleFIN was never set up) is listed apart, under "Other accounts". Each account is
// named on one row only, its own: a card a Plaid login brings only the statements of (an investment account, only the
// holdings of) is named on its SimpleFIN row with "Statements from Plaid" ("Holdings from Plaid"), and only counted on
// the Plaid row.
import { KIND_GROUPS, isPlaidStub } from "$lib/accounts";
import { accountName } from "$lib/types";
import type { PlaidAccount, PlaidItem, PlaidStatus, SettingsAccount } from "./types";

export interface BankConnection {
  /** Unique on the page, and kept while the page redraws: "plaid:<item id>" or "simplefin:<bank>". */
  key: string;
  provider: "plaid" | "simplefin";
  /** The bank's name, as the connection has it. */
  name: string;
  /** Plaid's connection. */
  item?: PlaidItem;
  /** The accounts it brings in, shown in full under it (not the hidden ones: they're listed together, apart). */
  accounts: SettingsAccount[];
  /** What its line under the name says: each of its accounts, with its last digits when they're known (and where its
   *  statements or holdings come from Plaid, that); on a Plaid row, how many more it brings only statements or holdings
   *  for, which another row names. */
  names: string[];
  /** A Plaid connection whose line names none of its accounts, as other rows name them all. */
  namesNone?: boolean;
}

const KIND_ORDER: string[] = KIND_GROUPS.flatMap(([, kinds]) => [...kinds]);
const byKind = (a: SettingsAccount, b: SettingsAccount) =>
  KIND_ORDER.indexOf(a.kind) - KIND_ORDER.indexOf(b.kind) || accountName(a).localeCompare(accountName(b));
const masked = (name: string, mask?: string | null) => (mask ? `${name} ··${mask}` : name);

/** A Plaid account's name as the line shows it: yours if it's matched to one of your accounts, else Plaid's. */
function plaidName(p: PlaidAccount, mine: Map<string, SettingsAccount>): string {
  const a = p.account_id ? mine.get(p.account_id) : undefined;
  return masked(a ? accountName(a) : p.name || p.official_name || "Account", p.mask ?? a?.plaid_link?.mask);
}

/** The accounts a Plaid connection reads, as its line and its Remove dialog count them: a bank connection's bank and
 *  card accounts, an investment connection's investment accounts; not the ones left out. */
export function itemAccounts(it: PlaidItem): PlaidAccount[] {
  const list = it.bank ? it.accounts.filter((p) => p.type !== "investment") : it.accounts;
  return list.filter((p) => !p.ignored && p.account_id !== "ignore");
}

/**
 * The page's connections, in the order they're listed (by bank, then the older Plaid connection first), and the
 * accounts none of them brings in (`other`, not hidden ones). `simplefin` is whether SimpleFIN is connected.
 */
export function bankConnections(accounts: SettingsAccount[], plaid: PlaidStatus | null, simplefin: boolean):
  { connections: BankConnection[]; other: SettingsAccount[] } {
  const mine = new Map(accounts.map((a) => [a.id, a]));
  const owned = new Set<string>();
  // The accounts a Plaid login brings only statements or holdings for, with what their own row says about it.
  const fromPlaid = new Map<string, string>();
  const out: BankConnection[] = [];
  for (const it of plaid?.items ?? []) {
    const reads = itemAccounts(it);
    // Its own: the ones whose transactions come through it. A card it only brings statements for stays SimpleFIN's, and
    // so is named there; so is one another Plaid login already has.
    const ownsIt = (a: SettingsAccount) => (isPlaidStub(a.id) || a.provider === "plaid") && !owned.has(a.id);
    const own: SettingsAccount[] = [];
    const names: string[] = [];
    let lent = 0;
    for (const p of reads) {
      const a = p.account_id ? mine.get(p.account_id) : undefined;
      if (a && ownsIt(a)) { own.push(a); names.push(plaidName(p, mine)); }
      else if (a) { lent++; if (!isPlaidStub(a.id) && a.provider !== "plaid") fromPlaid.set(a.id, it.bank ? "Statements from Plaid" : "Holdings from Plaid"); }
      else names.push(plaidName(p, mine));
    }
    for (const a of own) owned.add(a.id);
    const namesNone = !names.length && lent > 0;
    if (lent) names.push(`${it.bank ? "Statements" : "Holdings"} for ${names.length ? `${lent} more` : lent} ${lent === 1 ? "account" : "accounts"}`);
    out.push({ key: `plaid:${it.item_id}`, provider: "plaid", name: it.institution_name || "Plaid connection", item: it,
      accounts: own.filter((a) => !a.hidden).sort(byKind), names, namesNone });
  }
  if (simplefin) {
    const banks = new Map<string, SettingsAccount[]>();
    for (const a of accounts) {
      if (owned.has(a.id) || isPlaidStub(a.id) || a.provider === "plaid") continue;
      const org = a.org?.trim() || "SimpleFIN";
      banks.set(org, [...(banks.get(org) ?? []), a]);
      owned.add(a.id);
    }
    for (const [org, list] of banks) {
      const all = list.sort(byKind);
      out.push({ key: `simplefin:${org}`, provider: "simplefin", name: org, accounts: all.filter((a) => !a.hidden),
        names: all.map((a) => masked(accountName(a), a.plaid_link?.mask) + (fromPlaid.has(a.id) ? ` (${fromPlaid.get(a.id)})` : "")) });
    }
  }
  const created = (c: BankConnection) => c.item?.created_at ?? "";
  out.sort((a, b) => a.name.localeCompare(b.name) || created(a).localeCompare(created(b)));
  return { connections: out, other: accounts.filter((a) => !owned.has(a.id) && !a.hidden).sort(byKind) };
}

/** SimpleFIN's messages, each given to the bank it names as a whole word or words, the longest name where several do
 *  ("Ally Bank: …" goes to Ally Bank, not Ally). The ones that name no bank (`general`) are about SimpleFIN as a whole;
 *  so are all of them for the row of accounts with no bank ("SimpleFIN"), which is left out. */
export function sortWarnings(warnings: string[], banks: string[]): { byBank: Record<string, string[]>; general: string[] } {
  const named = banks.filter((b) => b !== "SimpleFIN").sort((a, b) => b.length - a.length);
  const test = (w: string, bank: string) =>
    new RegExp(`(^|[^\\p{L}\\p{N}])${bank.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}($|[^\\p{L}\\p{N}])`, "iu").test(w);
  const byBank: Record<string, string[]> = {};
  const general: string[] = [];
  for (const w of warnings) {
    const bank = named.find((b) => test(w, b));
    if (bank) (byBank[bank] ??= []).push(w); else general.push(w);
  }
  return { byBank, general };
}

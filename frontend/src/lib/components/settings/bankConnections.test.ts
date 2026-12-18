import { describe, expect, it } from "vitest";
import { bankConnections, itemAccounts, sortWarnings } from "./bankConnections";
import type { PlaidItem, PlaidStatus, SettingsAccount } from "./types";

const acct = (id: string, over: Partial<SettingsAccount> = {}): SettingsAccount => ({ id, name: id, kind: "checking", provider: "simplefin", ...over });
const item = (item_id: string, accounts: PlaidItem["accounts"], over: Partial<PlaidItem> = {}): PlaidItem => ({
  item_id, institution_name: "Sample Bank", products: ["transactions"], bank: true, last_sync: "2026-09-30 15:00:00", accounts, ...over });
const status = (items: PlaidItem[]): PlaidStatus => ({ configured: true, env: "production", client_id: "x", items, last_inv_sync: null, syncing: false,
  inv_accounts: 0, simplefin_connected: false, simplefin_last_sync: null, simplefin_seen: [] });

describe("bank connections", () => {
  it("tells two logins at one bank apart by their accounts and last digits, the older first", () => {
    const accounts = [acct("pl:a1", { name: "Joint Checking", provider: "plaid" }), acct("pl:b1", { name: "Cash Visa", kind: "credit", provider: "plaid" })];
    const st = status([
      item("b", [{ id: "b1", name: "Visa", type: "credit", mask: "4092", account_id: "pl:b1" }], { created_at: "2026-05-01 10:00:00" }),
      item("a", [{ id: "a1", name: "Checking", type: "depository", mask: "1111", account_id: "pl:a1" },
        { id: "a2", name: "Old", type: "depository", mask: "2222", account_id: null, ignored: 1 }], { created_at: "2026-02-01 10:00:00" }),
    ]);
    const { connections, other } = bankConnections(accounts, st, false);
    expect(connections.map((c) => [c.key, c.name, c.names])).toEqual([
      ["plaid:a", "Sample Bank", ["Joint Checking ··1111"]],
      ["plaid:b", "Sample Bank", ["Cash Visa ··4092"]],
    ]);
    expect(connections.map((c) => c.accounts.map((a) => a.id))).toEqual([["pl:a1"], ["pl:b1"]]);
    expect(other).toEqual([]);
  });

  it("gives each SimpleFIN bank a row, leaves a card Plaid only brings statements for under SimpleFIN, and keeps hidden ones off the row's list", () => {
    const accounts = [
      acct("sf-chk", { org: "Sample Bank" }), acct("sf-sav", { org: "Sample Bank", kind: "savings", hidden: true }),
      acct("sf-card", { org: "Sample Card Co", kind: "credit", plaid_account_id: "p1", plaid_link: { institution: "Sample Card Co", mask: "4092", transactions: false, closed: null, due: null, statement_note: null } }),
      acct("sf-moved", { org: "Sample Card Co", kind: "credit", provider: "plaid" }),
    ];
    const st = status([item("cards", [{ id: "p1", name: "Visa", type: "credit", mask: "4092", account_id: "sf-card" },
      { id: "p2", name: "Other", type: "credit", mask: "7731", account_id: "sf-moved" }], { institution_name: "Sample Card Co", products: ["liabilities", "transactions"] })]);
    const { connections } = bankConnections(accounts, st, true);
    const by = Object.fromEntries(connections.map((c) => [c.key, c]));
    expect(Object.keys(by)).toEqual(["simplefin:Sample Bank", "plaid:cards", "simplefin:Sample Card Co"]);
    expect(by["simplefin:Sample Bank"].accounts.map((a) => a.id)).toEqual(["sf-chk"]);
    expect(by["simplefin:Sample Bank"].names).toEqual(["sf-chk"]);
    expect(by["simplefin:Sample Card Co"].accounts.map((a) => a.id)).toEqual(["sf-card"]);
    expect(by["simplefin:Sample Card Co"].names).toEqual(["sf-card ··4092", "statements from Plaid"]);
    expect(by["simplefin:Sample Card Co"].plaidNotes).toEqual(["Statements for this account come from Plaid."]);
    expect(by["plaid:cards"].accounts.map((a) => a.id)).toEqual(["sf-moved"]);
    expect(by["plaid:cards"].names).toEqual(["sf-moved ··7731", "Statements for 1 more account"]);
  });

  it("names each account on one row only: a card with Plaid's statements and SimpleFIN's transactions, and two Plaid logins at one bank", () => {
    const link = { institution: "Sample Bank", mask: "4092", transactions: false, closed: null, due: null, statement_note: null };
    const accounts = [
      acct("sf-card", { name: "Example Card", org: "Sample Bank", kind: "credit", plaid_account_id: "c1", plaid_link: link }),
      acct("pl:a1", { name: "Joint Checking", provider: "plaid" }), acct("pl:b1", { name: "Cash Visa", kind: "credit", provider: "plaid" }),
      acct("sf-inv", { name: "Brokerage", org: "Sample Bank", kind: "investment" }),
    ];
    const st = status([
      item("a", [{ id: "a1", name: "Checking", type: "depository", mask: "1111", account_id: "pl:a1" },
        { id: "c1", name: "Card", type: "credit", mask: "4092", account_id: "sf-card" }], { created_at: "2026-02-01 10:00:00" }),
      item("b", [{ id: "b1", name: "Visa", type: "credit", mask: "7731", account_id: "pl:b1" },
        { id: "a1b", name: "Checking", type: "depository", mask: "1111", account_id: "pl:a1" }], { created_at: "2026-05-01 10:00:00" }),
      item("cards", [{ id: "c2", name: "Card", type: "credit", mask: "4092", account_id: "sf-card" }], { products: ["liabilities"] }),
      item("inv", [{ id: "i1", name: "Brokerage", type: "investment", mask: "0001", account_id: "sf-inv" }], { bank: false, products: ["investments"] }),
    ]);
    const { connections } = bankConnections(accounts, st, true);
    // The accounts named (without their note), leaving out the counts of the ones another row names.
    const named = connections.flatMap((c) => c.names.filter((n) => !/^(Statements|Holdings) for |^(statements|holdings) from Plaid/.test(n)));
    const listed = connections.flatMap((c) => c.accounts.map((a) => a.id));
    expect(named.filter((n, i) => named.indexOf(n) !== i)).toEqual([]);
    expect(listed.filter((id, i) => listed.indexOf(id) !== i)).toEqual([]);
    const by = Object.fromEntries(connections.map((c) => [c.key, c]));
    expect(by["simplefin:Sample Bank"].names).toEqual(["Example Card ··4092", "Brokerage", "statements from Plaid for 1", "holdings from Plaid for 1"]);
    expect(by["simplefin:Sample Bank"].plaidNotes).toEqual(["Statements for 1 of these accounts come from Plaid.", "Holdings for 1 of these accounts come from Plaid."]);
    expect(by["simplefin:Sample Bank"].accounts.map((a) => a.id)).toEqual(["sf-card", "sf-inv"]);
    // A duplicate login's checking account is not "statements": it brings that account's transactions in full.
    expect(by["plaid:a"].names).toEqual(["Joint Checking ··1111", "Statements for 1 more account"]);
    expect(by["plaid:b"].names).toEqual(["Cash Visa ··7731"]);
    // A login that owns none of what it reads still has its row (Sync, Reconnect, Remove), and says what it brings.
    expect(by["plaid:cards"].names).toEqual(["Statements for 1 account"]);
    expect(by["plaid:cards"].namesNone).toBe(true);
    expect(by["plaid:a"].namesNone).toBe(false);
    expect(by["plaid:b"].namesNone).toBe(false);
    expect(by["plaid:cards"].accounts).toEqual([]);
    expect(by["plaid:inv"].names).toEqual(["Holdings for 1 account"]);
  });

  it("does not call a duplicate login's account \"statements\"; a login that reads only owned accounts names none and shows when it was made", () => {
    const accounts = [acct("pl:a1", { name: "Joint Checking", provider: "plaid" })];
    const st = status([
      item("a", [{ id: "a1", name: "Checking", type: "depository", mask: "1111", account_id: "pl:a1" }], { created_at: "2026-02-01 10:00:00" }),
      item("dup", [{ id: "d1", name: "Checking", type: "depository", mask: "1111", account_id: "pl:a1" }], { created_at: "2026-05-01 10:00:00" }),
    ]);
    const by = Object.fromEntries(bankConnections(accounts, st, false).connections.map((c) => [c.key, c]));
    expect(by["plaid:a"].names).toEqual(["Joint Checking ··1111"]);
    expect(by["plaid:dup"].names).toEqual([]);
    expect(by["plaid:dup"].namesNone).toBe(true);
  });

  it("names a hidden account only in the Hidden list, not on its connection's line, and counts them on a row that has nothing else", () => {
    const accounts = [
      acct("sf-chk", { name: "Everyday Checking", org: "Sample Bank" }), acct("sf-sav", { name: "Old Savings", org: "Sample Bank", kind: "savings", hidden: true }),
      acct("sf-gone", { name: "Closed Card", org: "Sample Card Co", kind: "credit", hidden: true }),
      acct("pl:a1", { name: "Joint Checking", provider: "plaid" }), acct("pl:a2", { name: "Spare Savings", kind: "savings", provider: "plaid", hidden: true }),
      acct("pl:b1", { name: "Hidden Visa", kind: "credit", provider: "plaid", hidden: true }),
    ];
    const st = status([
      item("a", [{ id: "a1", name: "Checking", type: "depository", mask: "1111", account_id: "pl:a1" },
        { id: "a2", name: "Savings", type: "depository", mask: "2222", account_id: "pl:a2" }]),
      item("b", [{ id: "b1", name: "Visa", type: "credit", mask: "4092", account_id: "pl:b1" }], { institution_name: "Other Bank" }),
    ]);
    const { connections } = bankConnections(accounts, st, true);
    const by = Object.fromEntries(connections.map((c) => [c.key, c]));
    const line = connections.map((c) => c.names.join(" · ")).join("\n");
    for (const name of ["Old Savings", "Closed Card", "Spare Savings", "Hidden Visa"]) expect(line).not.toContain(name);
    expect(by["simplefin:Sample Bank"].names).toEqual(["Everyday Checking"]);
    expect(by["plaid:a"].names).toEqual(["Joint Checking ··1111"]);
    expect(by["simplefin:Sample Card Co"].names).toEqual(["1 hidden account"]);
    expect(by["plaid:b"].names).toEqual(["1 hidden account"]);
    // The Remove dialog's count is still every account the connection reads, hidden ones too.
    expect(itemAccounts(by["plaid:a"].item!)).toHaveLength(2);
  });

  it("lists apart the accounts no connection brings in: a removed Plaid connection's, or any while SimpleFIN isn't set up", () => {
    const accounts = [acct("pl:gone", { provider: "plaid", kind: "investment" }), acct("sf-chk", { org: "Sample Bank" }), acct("sf-old", { hidden: true })];
    expect(bankConnections(accounts, status([]), false).other.map((a) => a.id)).toEqual(["sf-chk", "pl:gone"]);
    const withSf = bankConnections(accounts, null, true);
    expect(withSf.other.map((a) => a.id)).toEqual(["pl:gone"]);
    expect(withSf.connections.map((c) => c.name)).toEqual(["Sample Bank", "SimpleFIN"]);
  });

  it("gives each of SimpleFIN's messages to the bank it names, the longest name first, and keeps the rest general", () => {
    const { byBank, general } = sortWarnings(
      ["Ally Bank: log in again", "Ally: renew", "Bridge is slow", "Allyson Credit: down", "SimpleFIN is slow"],
      ["Ally", "Ally Bank", "SimpleFIN"]);
    expect(byBank).toEqual({ "Ally Bank": ["Ally Bank: log in again"], Ally: ["Ally: renew"] });
    expect(general).toEqual(["Bridge is slow", "Allyson Credit: down", "SimpleFIN is slow"]);
  });
});

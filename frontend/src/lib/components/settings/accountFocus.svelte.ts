// #accounts/connections?account=<id> opens that account's row in Accounts › Connections at its Statement section
// (Overview's "Enter Visa's latest statement" links here; the old #setup/accounts?account=<id> is sent here too).
// #accounts/connections?bank=<id> opens only the row of the bank connection that reads the account (an account's
// Reconnect on Accounts). The row picks the id up when it's drawn, which may be after the accounts load; the hash goes
// back to #accounts/connections, so the same link works again and a reload doesn't reopen it.
export const accountFocus = $state({ id: "", bank: "" });

const PATHS = ["accounts/connections", "setup/accounts", "settings/accounts", "setup/connections", "settings/connections"];

function fromHash(): void {
  const [path, query = ""] = location.hash.slice(1).split("?");
  if (!PATHS.includes(path)) return;
  const q = new URLSearchParams(query);
  const id = q.get("account"), bank = q.get("bank");
  if (!id && !bank) return;
  if (id) accountFocus.id = id;
  if (bank) accountFocus.bank = bank;
  history.replaceState(history.state, "", "#accounts/connections");
}
fromHash();
window.addEventListener("hashchange", fromHash);

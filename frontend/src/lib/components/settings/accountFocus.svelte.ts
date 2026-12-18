// #accounts/connections?account=<id> opens that account's row in Accounts › Connections at its Statement section
// (Overview's "Enter Visa's latest statement" links here; the old #setup/accounts?account=<id> is sent here too).
// #accounts/connections?item=<Plaid item id> opens only that Plaid connection's row (an account's Reconnect on Accounts:
// the login that needs you, which may only bring the account's statements while its transactions come from SimpleFIN). The row picks the id up when it's drawn, which may be after the accounts load; the hash goes
// back to #accounts/connections, so the same link works again and a reload doesn't reopen it.
export const accountFocus = $state({ id: "", item: "" });

const PATHS = ["accounts/connections", "setup/accounts", "settings/accounts", "setup/connections", "settings/connections"];

function fromHash(): void {
  const [path, query = ""] = location.hash.slice(1).split("?");
  if (!PATHS.includes(path)) return;
  const q = new URLSearchParams(query);
  const id = q.get("account"), item = q.get("item");
  if (!id && !item) return;
  if (id) accountFocus.id = id;
  if (item) accountFocus.item = item;
  history.replaceState(history.state, "", "#accounts/connections");
}
fromHash();
window.addEventListener("hashchange", fromHash);

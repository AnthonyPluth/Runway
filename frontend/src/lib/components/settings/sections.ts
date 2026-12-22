// Settings' tabs, in order, and which one a #setup/… link (or the one you were on last) opens. The bank connections
// (the old Accounts tab) are in Accounts › Connections now: the router sends #setup/accounts and #setup/connections there
// (lib/app.svelte.ts).
export const SECTIONS = [
  { id: "services", label: "Services" }, { id: "categories", label: "Categories" }, { id: "rules", label: "Rules" },
  { id: "notifications", label: "Notifications" }, { id: "data", label: "Data" },
];

// Tabs that were renamed or merged into another, so old links still land there: Advanced is now Data (which holds
// Backup too); Extension (the browser extension's, whose store list is now the store imports') is part of Services, the
// optional services that were at the end of the old Accounts tab.
const ALIASES: Record<string, string> = { advanced: "data", backup: "data", extension: "services" };

/** The tab to show: the one asked for (or where you were last), else Services (what the old first tab, Accounts, held
 *  besides the banks). */
export function resolveSection(wanted: string): string {
  const id = ALIASES[wanted] ?? wanted;
  return SECTIONS.some((s) => s.id === id) ? id : "services";
}

// The tab you were on last, so #setup (the sidebar link) opens where you left off, like the classic app.
let lastSection = "";

/** The tab a #setup/<sub> address shows. */
export function shownSection(sub: string): string {
  lastSection = sub || lastSection;
  return resolveSection(lastSection);
}

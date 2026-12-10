// Settings' tabs, in order, and which one a #setup/… link (or the one you were on last) opens.
export const SECTIONS = [
  { id: "accounts", label: "Accounts" }, { id: "categories", label: "Categories" },
  { id: "rules", label: "Rules" }, { id: "notifications", label: "Notifications" }, { id: "data", label: "Data" },
];

// Tabs that were renamed or merged into another, so old links still land there: Advanced is now Data (which holds
// Backup too); Connections (the banks and the optional services) is now part of Accounts, and so is Extension (the
// browser extension's, whose store list is now the store imports').
const ALIASES: Record<string, string> = {
  advanced: "data", backup: "data", connections: "accounts", extension: "accounts", services: "accounts",
};

/** The tab to show: the one asked for (or where you were last), else Accounts (where banks are connected, too). */
export function resolveSection(wanted: string): string {
  const id = ALIASES[wanted] ?? wanted;
  return SECTIONS.some((s) => s.id === id) ? id : "accounts";
}

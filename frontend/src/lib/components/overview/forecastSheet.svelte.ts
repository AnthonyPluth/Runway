// Whether Overview's forecast settings sheet is open. Kept here rather than in the sheet, so anything can open it (the
// getting-started checklist, the line under the verdict) and it stays open while Overview loads its figures again.
export const forecastSheet = $state({ open: false });

// The final review of getting started ("Review your forecast"): it shows once the four steps are done, and this brings
// it back from the forecast settings after setup was finished.
export const setupReview = $state({ open: false });

// The Dashboard's route, and the old name for it (#overview, which lib/app.svelte.ts redirects to #dashboard).
const DASHBOARD = ["dashboard", "overview"];

/** The sheet lives on the Dashboard itself: from anywhere else (Needs attention, #dashboard/attention or the shell's sheet,
 *  where the getting-started checklist can be), it goes there with the sheet open. */
export function openForecastSettings(): void {
  forecastSheet.open = true;
  const path = location.hash.slice(1).split("?")[0];
  if (path.includes("/") || !DASHBOARD.includes(path || "dashboard")) location.hash = "#dashboard";
}

// #dashboard?forecast (or the old #overview?forecast) opens it from anywhere (Accounts › Connections, the README). The hash
// goes back to #dashboard, so the same link works again and a reload doesn't reopen it; leaving the Dashboard closes it.
function fromHash(): void {
  const [path, query = ""] = location.hash.slice(1).split("?");
  if (!DASHBOARD.includes(path.split("/")[0] || "dashboard")) { forecastSheet.open = false; return; }
  if (!query.split("&").includes("forecast")) return;
  forecastSheet.open = true;
  history.replaceState(history.state, "", "#dashboard");
}
fromHash();
window.addEventListener("hashchange", fromHash);

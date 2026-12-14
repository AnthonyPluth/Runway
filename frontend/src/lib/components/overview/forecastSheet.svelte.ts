// Whether Overview's forecast settings sheet is open. Kept here rather than in the sheet, so anything can open it (the
// getting-started checklist, the line under the verdict) and it stays open while Overview loads its figures again.
export const forecastSheet = $state({ open: false });

// The final review of getting started ("Review your forecast"): it shows once the four steps are done, and this brings
// it back from the forecast settings after setup was finished.
export const setupReview = $state({ open: false });

/** The sheet lives on the Overview itself: from another view of it (Needs attention, #overview/attention, where the
 *  getting-started checklist can be), it goes there with the sheet open. */
export function openForecastSettings(): void {
  forecastSheet.open = true;
  if (location.hash.slice(1).split("?")[0].startsWith("overview/")) location.hash = "#overview";
}

// #overview?forecast opens it from anywhere (Settings → Accounts, the README). The hash goes back to #overview, so
// the same link works again and a reload doesn't reopen it; leaving Overview closes it.
function fromHash(): void {
  const [path, query = ""] = location.hash.slice(1).split("?");
  if ((path.split("/")[0] || "overview") !== "overview") { forecastSheet.open = false; return; }
  if (!query.split("&").includes("forecast")) return;
  forecastSheet.open = true;
  history.replaceState(history.state, "", "#overview");
}
fromHash();
window.addEventListener("hashchange", fromHash);

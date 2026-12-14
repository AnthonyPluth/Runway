// Putting the getting-started checklist away, with Undo: from the checklist itself (Dismiss, Finish setup) and from its
// row on Needs attention. Saved as `setup_dismissed` (POST /api/settings), then Runway's state is read again.
import { act } from "$lib/act";
import { api } from "$lib/api";
import { app, refreshState } from "$lib/app.svelte";
import { undoable } from "$lib/undo";
import { setupReview } from "./forecastSheet.svelte";

export async function setSetupDismissed(on: boolean): Promise<void> {
  await api("/api/settings", { method: "POST", body: { setup_dismissed: on } });
  await refreshState();
}

/** What putting it away changes, read before saving: the saved flag and a review brought back from the forecast
 *  settings. Undo puts back both as they were (a reopened review starts from dismissed). */
export type SetupWas = { dismissed: boolean; reopened: boolean };
export const setupBefore = (): SetupWas => ({ dismissed: !!app.state?.setup?.dismissed, reopened: setupReview.open });

/** Once it's saved as put away: a brought-back review goes with the checklist too, not only the saved flag. */
export function putSetupAway(was: SetupWas): void {
  setupReview.open = false;
  undoable("Setup checklist dismissed", async () => { await setSetupDismissed(was.dismissed); setupReview.open = was.reopened; });
}

/** Dismiss: saved first, so a failure (said in a toast) leaves the checklist up. */
export async function dismissSetup(): Promise<void> {
  const was = setupBefore();
  if (!(await act(async () => { await setSetupDismissed(true); }))) return;
  putSetupAway(was);
}

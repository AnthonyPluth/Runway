// The forecast's status, from its lowest point: Heads up when the balance goes below zero, Tight when it stays at zero
// or above but under the cushion you set in the forecast settings ($500 unless changed), On track otherwise.
export type ForecastStatus = "on-track" | "tight" | "heads-up";

/** The cushion when none is set: what GET /api/state answers then. */
export const DEFAULT_CUSHION = 500;

export const STATUS_WORDS: Record<ForecastStatus, string> = { "on-track": "On track", tight: "Tight", "heads-up": "Heads up" };

/** null when there's no lowest point: no account is in the forecast. The balance is rounded to the cent first (half a
 *  cent away from zero), so a low of −$0.004 is $0.00; a cushion of 0 never gives Tight. */
export function forecastStatus(low: { balance: number } | null, cushion: number): ForecastStatus | null {
  if (!low) return null;
  const balance = (Math.sign(low.balance) * Math.round(Math.abs(low.balance) * 100)) / 100;
  if (balance < 0) return "heads-up";
  return balance < cushion ? "tight" : "on-track";
}

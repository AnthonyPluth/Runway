// What the Retirement tab of Investments and the Plan page share: where the plan comes from, the dollars each browser looks
// at it in, and the headline figures the planner shows, worked out by planner.ts exactly as RetirementPlanner does.
import { api } from "$lib/api";
import { agesFit, copyPlan, type Dollars, num, planUsable, project, projectable, projectionIn, type Projection } from "./planner";
import type { InvAccount, PlanData, RetirementPlan } from "./types";

/** The plan with how many investment accounts its starting figure adds up (the ones Investments counts). */
export interface LoadedPlan { plan: PlanData; accounts: number }

/** The plan comes with the investments data (it starts from the portfolio's value and history), which works without any
 *  investment accounts: the planner then starts from Runway's own figures. */
export async function loadPlan(): Promise<LoadedPlan> {
  const r = await api<{ plan: PlanData; accounts?: InvAccount[] }>("/api/investments?period=1Y");
  if (!r.plan) throw new Error("The plan didn’t come back");
  return { plan: r.plan, accounts: (r.accounts ?? []).filter((a) => !a.hidden && !a.duplicate_of).length };
}

/** Today's or future dollars is a way of looking at the plan rather than part of it, so each browser remembers its own
 *  choice (the plan is the household's). Without storage it is today's dollars. */
export const DOLLARS_KEY = "runway.planner.dollars";
export function storedDollars(): Dollars {
  try { return localStorage.getItem(DOLLARS_KEY) === "future" ? "future" : "today"; } catch { return "today"; }
}

export type Headline =
  | { state: "empty" }                 // nothing invested and no plan of your own yet
  | { state: "review" }                // still Runway's own figures: the household hasn't confirmed a first plan
  | { state: "ages"; agesOk: boolean } // ages that can't be projected
  | { state: "projection"; shown: Projection; plan: RetirementPlan; dollars: Dollars };

/** What the planner would show at the top for this saved plan. */
export function headline(data: PlanData, dollars: Dollars): Headline {
  if (data.current <= 0 && data.is_default) return { state: "empty" };
  if (data.is_default) return { state: "review" };
  const plan = copyPlan(data.plan);
  if (!planUsable(plan, data.year)) return { state: "ages", agesOk: agesFit(plan, data.year) };
  const proj = project(projectable(plan), data.current, data.year, data.assets);
  return { state: "projection", shown: projectionIn(proj, data.year, num(plan.inflation), dollars), plan, dollars };
}

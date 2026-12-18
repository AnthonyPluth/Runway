// What the Dashboard's cards share: the card's surface, and the Spending card's over-budget line.
import type { BudgetMonth } from "$lib/components/budget/types";

/** A card: the surface, 16px corners, and its padding (14px by 12px on a phone, 16px by 18px on a computer). On a phone it
 *  sits 8px from the screen's edges, inside <main>'s 16px padding. */
export const CARD = "min-w-0 rounded-2xl bg-card px-3 py-3.5 phone:-mx-2 desktop:px-[18px] desktop:py-4";

/** "A", "A and B", "A, B and C". */
export const listOf = (xs: string[]) => (xs.length < 3 ? xs.join(" and ") : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`);

/** The top-level categories over budget this month, as the Budgets list counted them: spent past what's available (the
 *  budget, with what rolled over), in budget order. */
export const overBudget = (budget: Pick<BudgetMonth, "categories">): string[] =>
  budget.categories.filter((c) => c.depth === 0 && c.budget && c.budget > 0 && c.spent > (c.available || c.budget)).map((c) => c.name);

/** "Over budget in Dining out and Shopping", or "" when nothing is. */
export const overBudgetLine = (budget: Pick<BudgetMonth, "categories">): string => {
  const over = overBudget(budget);
  return over.length ? `Over budget in ${listOf(over)}` : "";
};

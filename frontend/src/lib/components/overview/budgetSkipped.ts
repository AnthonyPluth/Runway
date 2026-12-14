// The sentence "What the forecast counts" ends with about budgets the forecast leaves out, and why.

/** "Left out: Mortgage and Utilities, which recurring items already cover; Medical, whose account isn't in the forecast." */
export function budgetSkipped(skipped: { category: string; reason: string }[]): string {
  if (!skipped.length) return "";
  const list = (xs: string[]) => (xs.length < 3 ? xs.join(" and ") : xs.slice(0, -1).join(", ") + " and " + xs[xs.length - 1]);
  const by: Record<string, string[]> = {};
  for (const k of skipped) (by[k.reason] ||= []).push(k.category);
  return " Left out: " + Object.entries(by).map(([reason, cats]) => {
    const why = reason.startsWith("a recurring") ? (cats.length > 1 ? "which recurring items already cover" : "which a recurring item already covers")
      : reason.startsWith("its account") ? (cats.length > 1 ? "whose accounts aren't in the forecast" : "whose account isn't in the forecast")
      : reason.startsWith("its card isn't") ? (cats.length > 1 ? "whose cards aren't paid from a forecast account" : "whose card isn't paid from a forecast account")
      : reason.startsWith("its card's statement") ? (cats.length > 1 ? "whose cards' statements are out of date" : "whose card's statement is out of date") : reason;
    return `${list(cats)}, ${why}`;
  }).join("; ") + ".";
}


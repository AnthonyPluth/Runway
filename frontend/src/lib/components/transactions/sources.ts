// Who set a transaction's category (`category_source`), in words: "Set by a rule", "Suggested by the AI".
const SOURCES: Record<string, string> = {
  manual: "you", ai: "the AI", rule: "a rule", history: "your past choices", memory: "your past choices", retail: "the store order",
  department: "the store order", auto: "Runway", recurring: "its recurring item",
};

/** Who `source` is, in words ("" when there's none). An unknown one is said as it is. */
export const sourceLabel = (source: string | null | undefined): string => (source ? SOURCES[source] ?? source : "");

/** How a transaction's category was set, after "Set": "by a rule", "by the store order", and for one categorized by its
 * emailed receipt's items (`retailer` "receipt") "from receipt" ("" when there's no source). */
export const setByLabel = (source: string | null | undefined, retailer?: string | null): string =>
  !source ? "" : retailer === "receipt" && (source === "retail" || source === "department") ? "from receipt" : `by ${sourceLabel(source)}`;

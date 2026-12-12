import { describe, expect, it } from "vitest";
import { tx } from "../../../test/fixtures";
import { alternatives } from "./reviewCard";

describe("alternatives", () => {
  const cats = ["Coffee", "Groceries", "Dining", "Gas", "Card payment"].map((name) => ({ name, path: [name], depth: 0, top: name, is_transfer: name === "Card payment" ? 1 : 0 }));
  it("offers the two most used other categories of the same direction, never a transfer's", () => {
    const t = tx({ id: "t", category: "Coffee", amount: -5 });
    const rows = [
      ...["Groceries", "Groceries", "Dining", "Dining", "Dining", "Gas", "Coffee", "Card payment"].map((category, i) => tx({ id: `r${i}`, category, amount: -10 })),
      tx({ id: "in", category: "Gas", amount: 50 }),
    ];
    expect(alternatives(t, rows, cats)).toEqual(["Dining", "Groceries"]);
  });
});

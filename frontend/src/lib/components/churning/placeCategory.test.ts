import { describe, expect, it } from "vitest";
import MapPin from "@lucide/svelte/icons/map-pin";
import ShoppingCart from "@lucide/svelte/icons/shopping-cart";
import { PLACE_CATEGORIES, placeCategory, placeIcon } from "./placeCategory";

// Made-up categories, as a Runway might name them: top-level ones, a few under a parent, and some that never count.
const CATS = [
  { name: "Food & Dining", parent: null }, { name: "Restaurants", parent: "Food & Dining" }, { name: "Groceries", parent: "Food & Dining" },
  { name: "Auto & Transport", parent: null }, { name: "Gas & Fuel", parent: "Auto & Transport" },
  { name: "Travel", parent: null }, { name: "Hotels", parent: "Travel" },
  { name: "Health", parent: null }, { name: "Pharmacy", parent: "Health" },
  { name: "Transfer", parent: null, is_transfer: true }, { name: "Paycheck", parent: null, is_income: true },
];

describe("placeCategory", () => {
  it("maps Apple's kinds of place to the categories the issue names", () => {
    for (const kind of ["Restaurant", "Cafe", "Bakery"]) expect(placeCategory(kind, CATS)).toBe("Restaurants");
    expect(placeCategory("FoodMarket", CATS)).toBe("Groceries");
    expect(placeCategory("GasStation", CATS)).toBe("Gas & Fuel");
    expect(placeCategory("EVCharger", CATS)).toBe("Gas & Fuel");
    expect(placeCategory("Hotel", CATS)).toBe("Hotels");
    expect(placeCategory("Pharmacy", CATS)).toBe("Pharmacy");
  });

  it("matches names ignoring case, and takes a subcategory before a top-level one", () => {
    const cats = [{ name: "TRAVEL", parent: null }, { name: "dining", parent: null }, { name: "Dining Out", parent: "Fun" }];
    expect(placeCategory("Hotel", cats)).toBe("TRAVEL");
    expect(placeCategory("Restaurant", cats)).toBe("Dining Out");   // the child, though "dining" comes first in the table
    expect(placeCategory("Restaurant", [{ name: "Dining", parent: null }])).toBe("Dining");
  });

  it("among the same level, takes the name the table lists first", () => {
    const cats = [{ name: "Travel", parent: null }, { name: "Lodging", parent: null }];
    expect(placeCategory("Hotel", cats)).toBe("Lodging");
  });

  it("finds nothing (base rates) for a kind it doesn't know, a place with no kind, or no category of that name", () => {
    expect(placeCategory("Marina", CATS)).toBeNull();
    expect(placeCategory(null, CATS)).toBeNull();
    expect(placeCategory("", CATS)).toBeNull();
    expect(placeCategory("toString", CATS)).toBeNull();   // a name every object has is still not a kind in the table
    expect(placeCategory("FoodMarket", [{ name: "Travel", parent: null }])).toBeNull();
    expect(placeCategory("Restaurant", [])).toBeNull();
  });

  it("never picks a transfer or income category", () => {
    const cats = [{ name: "Gas", parent: null, is_transfer: true }, { name: "Restaurants", parent: null, is_income: 1 }];
    expect(placeCategory("GasStation", cats)).toBeNull();
    expect(placeCategory("Restaurant", cats)).toBeNull();
  });

  it("lists each kind's names in lower case, so they match ignoring case", () => {
    for (const names of Object.values(PLACE_CATEGORIES)) for (const n of names) expect(n).toBe(n.toLowerCase());
  });

  it("gives a place an icon by its kind, and a pin for any other", () => {
    expect(placeIcon("FoodMarket")).toBe(ShoppingCart);
    expect(placeIcon("Marina")).toBe(MapPin);
    expect(placeIcon(null)).toBe(MapPin);
  });
});

import { describe, expect, it } from "vitest";
import { itemName, numberLine, orderLabel, orderLinkText, receiptLabel, receiptTitle, shortName, storeName, unlinkText, type RetailOrder } from "./retail";

describe("orderLabel", () => {
  it("names the store, where it was bought and how many items", () => {
    expect(orderLabel({ retailer: "amazon", items: 3 })).toBe("Amazon · 3 items");
    expect(orderLabel({ retailer: "target", channel: "store", items: 1 })).toBe("Target in store · 1 item");
    expect(orderLabel({ retailer: "target", channel: "online" })).toBe("Target");
  });
  it("falls back to the retailer's own name", () => {
    expect(orderLabel({ retailer: "wayfair", items: 0 })).toBe("wayfair");
  });
});

describe("an emailed receipt's wording", () => {
  const order = (extra: Partial<RetailOrder>): RetailOrder => ({ id: "x", retailer: "receipt", order_number: "m1", items: [], charges: [], url: null, ...extra });

  it("names it by the payee and calls it a receipt", () => {
    expect(receiptLabel({ retailer: "receipt", items: 2 }, "Fernhill Outfitters")).toBe("Receipt: Fernhill Outfitters");
    expect([receiptTitle({ retailer: "receipt" }, false), receiptTitle({ retailer: "receipt" }, true)]).toEqual(["Show what was on this receipt", "Hide the receipt"]);
    const r = order({ payee: "Fernhill Outfitters" });
    expect([storeName(r), orderLinkText(r), unlinkText(r)]).toEqual(["Fernhill Outfitters", "Open the email", "Not this receipt"]);
  });

  it("leaves a store order's as it was", () => {
    expect(receiptLabel({ retailer: "amazon", items: 3 }, "AMZN Mktp")).toBe("Receipt: Amazon · 3 items");
    expect([receiptTitle({ retailer: "target" }, false), receiptTitle({ retailer: "costco" }, true)]).toEqual(["Show what was in this Target order", "Hide the store order"]);
    const t = order({ retailer: "target", channel: "store", order_number: "900-1", url: "https://www.target.com/orders" });
    expect([storeName(t), orderLinkText(t), unlinkText(t)]).toEqual(["Target", "Open on target.com", "Not this transaction"]);
  });
});

describe("a Costco item's name", () => {
  it.each([
    ["SPARKLING WTR 35/12OZ T9H6P120", "Sparkling Wtr 35/12oz", "Sparkling Wtr"],
    ["OLIVE OIL 2L P210 SL365", "Olive Oil 2L", "Olive Oil"],
    ["J&J 3PC SET FY27", "J&J 3pc Set", "J&J 3pc Set"],
    ["KS PAPER TOWEL 12PK P144", "KS Paper Towel 12pk", "KS Paper Towel"],
    ["GRANOLA CLSTRS 2/1KG T9H6P120", "Granola Clstrs 2/1kg", "Granola Clstrs"],
    ["SHELF BIN 9X5 T4H6 C3", "Shelf Bin", "Shelf Bin"],
    ["GIFT BAGS P=12 CU4 DOM22 9X5", "Gift Bags", "Gift Bags"],
    ["TRAY 9X5 ALUM P144", "Tray 9x5 Alum", "Tray 9x5 Alum"],
  ])("leaves the stock codes out of %s", (title, name, short) => {
    expect(itemName("costco", title)).toBe(name);
    expect(shortName("costco", title)).toBe(short);
  });

  it("keeps the first word of a name that is only codes, and an empty name as it is", () => {
    expect(itemName("costco", "P144 T9H6P120 FY27")).toBe("P144");
    expect(itemName("costco", "")).toBe("");
  });

  it("leaves a name with lowercase letters, and a size such as 8X10", () => {
    expect(itemName("costco", "Photo frame 8X10 P144")).toBe("Photo frame 8X10 P144");
    expect(shortName("costco", "Photo frame 8x10")).toBe("Photo frame 8x10");
    expect(itemName("costco", "PHOTO FRAME 8X10 P144")).toBe("Photo Frame 8x10");
    expect(itemName("costco", "PHOTO FRAME 9X5 MATTE")).toBe("Photo Frame 9x5 Matte");
  });

  it("leaves a Target name alone", () => {
    expect(itemName("target", "SPARKLING WTR 35/12OZ T9H6P120")).toBe("SPARKLING WTR 35/12OZ T9H6P120");
    expect(shortName("target", "Sparkling water 12-pack")).toBe("Sparkling water 12-pack");
  });
});

describe("an order's number", () => {
  const order = (order_number: string, channel: string, retailer = "costco") => ({ id: "x", retailer, channel, order_number, items: [], charges: [], url: null });

  it("is a receipt's in store and an order's online, shortened past 20 characters", () => {
    expect(numberLine(order("210000000000000000000017", "store"))).toBe("Receipt 2100…0017");
    expect(numberLine(order("12345678901234567890", "store"))).toBe("Receipt 12345678901234567890");
    expect(numberLine(order("111-0000000-0000001", "online", "amazon"))).toBe("Order 111-0000000-0000001");
    expect(numberLine(order("m1", "email", "receipt"))).toBe("");
  });
});

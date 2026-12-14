import { describe, expect, it } from "vitest";
import { orderHeading, orderLabel, orderLinkText, receiptLabel, receiptTitle, unlinkText, type RetailOrder } from "./retail";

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
    expect([orderHeading(r), orderLinkText(r), unlinkText(r)]).toEqual(["Fernhill Outfitters", "Open the email", "Not this receipt"]);
  });

  it("leaves a store order's as it was", () => {
    expect(receiptLabel({ retailer: "amazon", items: 3 }, "AMZN Mktp")).toBe("Receipt: Amazon · 3 items");
    expect([receiptTitle({ retailer: "target" }, false), receiptTitle({ retailer: "costco" }, true)]).toEqual(["Show what was in this Target order", "Hide the store order"]);
    const t = order({ retailer: "target", channel: "store", order_number: "900-1", url: "https://www.target.com/orders" });
    expect([orderHeading(t), orderLinkText(t), unlinkText(t)]).toEqual(["Target purchase 900-1", "Open on target.com", "Not this transaction"]);
  });
});

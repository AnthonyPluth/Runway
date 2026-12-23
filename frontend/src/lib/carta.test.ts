import { describe, expect, it } from "vitest";
import { cartaSyncMessage } from "./carta";

describe("cartaSyncMessage", () => {
  it("counts what was read, in the singular and the plural", () => {
    expect(cartaSyncMessage({ companies: 1, grants: 2, saved: true })).toBe("Carta: 1 company, 2 grants");
    expect(cartaSyncMessage({ companies: 2, grants: 1 })).toBe("Carta: 2 companies, 1 grant");
  });

  it("says a read that saved nothing was a test read", () => {
    expect(cartaSyncMessage({ companies: 1, grants: 2, saved: false })).toBe("Carta test read: 1 company, 2 grants (not saved)");
  });
});

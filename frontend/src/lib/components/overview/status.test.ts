import { describe, expect, it } from "vitest";
import { forecastStatus, STATUS_WORDS } from "./status";

const at = (balance: number, cushion = 500) => forecastStatus({ balance }, cushion);

describe("forecastStatus", () => {
  it("reads Heads up below zero, Tight from zero to under the cushion, On track from the cushion up", () => {
    expect(at(-0.01)).toBe("heads-up");
    expect(at(0)).toBe("tight");
    expect(at(499.99)).toBe("tight");
    expect(at(500)).toBe("on-track");
    expect(at(12_000)).toBe("on-track");
  });

  it("rounds the low to the cent first", () => {
    expect(at(-0.004)).toBe("tight");
    expect(at(-0.005)).toBe("heads-up");
    expect(at(499.996)).toBe("on-track");
  });

  it("never reads Tight with a cushion of 0", () => {
    expect(at(0, 0)).toBe("on-track");
    expect(at(-0.01, 0)).toBe("heads-up");
  });

  it("has no status without a lowest point", () => {
    expect(forecastStatus(null, 500)).toBeNull();
  });

  it("words each status", () => {
    expect(STATUS_WORDS).toEqual({ "on-track": "On track", tight: "Tight", "heads-up": "Heads up" });
  });
});

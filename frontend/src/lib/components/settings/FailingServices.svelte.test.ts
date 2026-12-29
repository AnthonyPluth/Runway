// @vitest-environment jsdom
import { render, screen } from "@testing-library/svelte";
import { describe, expect, it } from "vitest";
import type { FailingKeys } from "$lib/api-types";
import FailingServices from "./FailingServices.svelte";

const fine: FailingKeys = { realie: null, finnhub: null, logodev: null, logodev_name: null };
const names = () => [...document.querySelectorAll("[data-service]")].map((e) => e.textContent);

describe("a service whose key is refused, or that keeps failing", () => {
  it("has no row while they all work", () => {
    render(FailingServices, { failing: fine });
    expect(names()).toEqual([]);
  });

  it.each([["realie", "Home values", "REALIE_API_KEY"], ["finnhub", "Live stock prices", "FINNHUB_API_KEY"],
    ["logodev", "Merchant and bank logos", "LOGODEV_TOKEN"], ["logodev_name", "Merchant and bank logos", "LOGODEV_SECRET"]] as const)(
    "%s has a row that needs attention, names its variable, and goes once it works again", async (key, name, variable) => {
      const { rerender } = render(FailingServices, { failing: { ...fine, [key]: "It said no" } });
      expect(names()).toEqual([name]);
      expect(document.querySelector("[data-status]")).toHaveTextContent("Needs attention");
      expect(document.querySelector("details")).toHaveTextContent(variable);
      expect(document.querySelector("details")).toHaveTextContent("It said no");
      await rerender({ failing: fine });
      expect(names()).toEqual([]);
    });

  it("says which of Logo.dev's lookups fail, and what to check when its key was refused", async () => {
    const { rerender } = render(FailingServices, { failing: { ...fine, logodev: "HTTP 401", logodev_name: "HTTP 500" } });
    expect(screen.getByText("Logo.dev lookups are failing.")).toBeInTheDocument();
    expect(document.querySelector("details details p")!.textContent).toBe("By website: HTTP 401\nBy name: HTTP 500");
    expect(screen.getByText(/Logo\.dev refused the key/)).toBeInTheDocument();
    await rerender({ failing: { ...fine, logodev_name: "HTTP 403" } });
    expect(screen.getByText("Logo.dev lookups by name are failing.")).toBeInTheDocument();
    expect(screen.getByText(/your plan may not include lookups by name/)).toBeInTheDocument();
    await rerender({ failing: { ...fine, logodev_name: "timed out" } });
    expect(screen.queryByText(/Logo\.dev refused the key/)).toBeNull();
  });
});

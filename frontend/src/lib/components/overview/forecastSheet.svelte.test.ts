// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";

afterEach(() => { history.replaceState(null, "", "#dashboard"); vi.resetModules(); });

describe("opening the forecast settings from a link", () => {
  it("opens for #dashboard?forecast and puts the address back to #dashboard", async () => {
    history.replaceState(null, "", "#dashboard?forecast");
    const { forecastSheet } = await import("./forecastSheet.svelte");
    expect(forecastSheet.open).toBe(true);
    expect(location.hash).toBe("#dashboard");
    forecastSheet.open = false;
    location.hash = "dashboard?forecast";
    await vi.waitFor(() => expect(forecastSheet.open).toBe(true));
    expect(location.hash).toBe("#dashboard");
  });

  it("still opens for the old #overview?forecast (a README link), and goes to #dashboard", async () => {
    history.replaceState(null, "", "#overview?forecast");
    const { forecastSheet } = await import("./forecastSheet.svelte");
    expect(forecastSheet.open).toBe(true);
    expect(location.hash).toBe("#dashboard");
  });

  it("opens on the Dashboard itself when asked from Needs attention, or from the attention sheet on another page", async () => {
    history.replaceState(null, "", "#budget");
    const first = await import("./forecastSheet.svelte");
    first.openForecastSettings();
    expect(location.hash).toBe("#dashboard");
    vi.resetModules();
    history.replaceState(null, "", "#dashboard/attention");
    const { forecastSheet, openForecastSettings } = await import("./forecastSheet.svelte");
    openForecastSettings();
    expect(forecastSheet.open).toBe(true);
    expect(location.hash).toBe("#dashboard");
    await new Promise((done) => setTimeout(done, 0));   // the hashchange it sets off keeps it open
    expect(forecastSheet.open).toBe(true);
  });

  it("stays shut on a plain #dashboard, and closes when you leave the Dashboard", async () => {
    history.replaceState(null, "", "#dashboard");
    const { forecastSheet, openForecastSettings } = await import("./forecastSheet.svelte");
    expect(forecastSheet.open).toBe(false);
    openForecastSettings();
    location.hash = "budget";
    await vi.waitFor(() => expect(forecastSheet.open).toBe(false));
  });
});

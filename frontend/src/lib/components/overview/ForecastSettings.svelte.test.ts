// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", async (orig) => ({ ...(await orig()), api: vi.fn() }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));

import { api } from "$lib/api";
import { app } from "$lib/app.svelte";
import { toast } from "svelte-sonner";
import ForecastSettings from "./ForecastSettings.svelte";
import { forecastSheet, openForecastSettings, setupReview } from "./forecastSheet.svelte";
import { viewport } from "$lib/phone.svelte";

const accounts = [
  { id: "chk", name: "Everyday Checking", kind: "checking" },
  { id: "sav", name: "High-Yield Savings", kind: "savings" },
  { id: "visa", name: "Rewards Visa", kind: "credit" },
];

beforeEach(() => {
  vi.mocked(api).mockReset();
  vi.mocked(toast.error).mockClear();
  vi.mocked(api).mockImplementation(async (path: string) => (path === "/api/accounts" ? accounts : path === "/api/state" ? { connected: true, primary_account: "sav", horizon_days: 60 } : {}));
  app.state = { connected: true, primary_account: "chk", horizon_days: 90 };
});
afterEach(() => { cleanup(); forecastSheet.open = false; setupReview.open = false; document.body.style.pointerEvents = ""; });

const open = async () => {
  const user = userEvent.setup();
  render(ForecastSettings, { label: "Everyday Checking" });
  await user.click(screen.getByRole("button", { name: /^Forecast settings/ }));
  await screen.findByRole("dialog", { name: "Forecast settings" });
  return user;
};

describe("ForecastSettings", () => {
  it("opens from the account name and lists only cash accounts", async () => {
    await open();
    await waitFor(() => expect(screen.getByRole("option", { name: "High-Yield Savings" })).toBeInTheDocument());
    expect(screen.queryByRole("option", { name: "Rewards Visa" })).not.toBeInTheDocument();
    expect(screen.getByLabelText("Primary account")).toHaveValue("chk");
    expect(screen.getByLabelText("Default forecast length (days)")).toHaveValue(90);
  });

  it("brings back the setup review and closes itself", async () => {
    history.replaceState(null, "", "#overview");
    const user = await open();
    await user.click(screen.getByRole("button", { name: "Review your setup" }));
    expect(setupReview.open).toBe(true);
    expect(forecastSheet.open).toBe(false);
    expect(location.hash).toBe("#overview");
  });

  it("on a phone, brings back the setup review on Needs attention", async () => {
    history.replaceState(null, "", "#overview");
    viewport.phone = true;
    try {
      const user = await open();
      await user.click(screen.getByRole("button", { name: "Review your setup" }));
      expect(setupReview.open).toBe(true);
      expect(forecastSheet.open).toBe(false);
      expect(location.hash).toBe("#dashboard/attention");
    } finally {
      viewport.phone = false;
      history.replaceState(null, "", "#overview");
    }
  });

  it("saves the primary account", async () => {
    const user = await open();
    await waitFor(() => expect(screen.getByRole("option", { name: "High-Yield Savings" })).toBeInTheDocument());
    await user.selectOptions(screen.getByLabelText("Primary account"), "sav");
    await waitFor(() => expect(api).toHaveBeenCalledWith("/api/settings", { method: "POST", body: { primary_account: "sav" } }));
    await waitFor(() => expect(app.state?.primary_account).toBe("sav"));
  });

  it("saves the forecast length and tells Overview, which loads it without drawing the page afresh", async () => {
    const onhorizon = vi.fn();
    const version = app.version;
    const user = userEvent.setup();
    render(ForecastSettings, { label: "Everyday Checking", onhorizon });
    await user.click(screen.getByRole("button", { name: /^Forecast settings/ }));
    const days = await screen.findByLabelText("Default forecast length (days)");
    await user.clear(days);
    await user.type(days, "60");
    await user.tab();
    await waitFor(() => expect(api).toHaveBeenCalledWith("/api/settings", { method: "POST", body: { horizon_days: 60 } }));
    await waitFor(() => expect(onhorizon).toHaveBeenCalledWith(60));
    expect(app.version).toBe(version);
    expect(screen.getByRole("dialog", { name: "Forecast settings" })).toBeInTheDocument();
  });

  it("shows the cushion, $500 unless changed, and says what it does", async () => {
    await open();
    const cushion = screen.getByLabelText("Cushion (dollars)");
    expect(cushion).toHaveValue(500);
    expect(cushion).toHaveAccessibleDescription("The forecast reads Tight when its lowest point is under this.");
  });

  it("shows the cushion you set", async () => {
    app.state = { ...app.state!, forecast_cushion: 750 };
    await open();
    expect(screen.getByLabelText("Cushion (dollars)")).toHaveValue(750);
  });

  it("saves the cushion, then reloads Overview's figures without closing", async () => {
    const onchange = vi.fn();
    const user = userEvent.setup();
    render(ForecastSettings, { label: "Everyday Checking", onchange });
    await user.click(screen.getByRole("button", { name: /^Forecast settings/ }));
    const cushion = await screen.findByLabelText("Cushion (dollars)");
    await user.clear(cushion);
    await user.type(cushion, "800");
    await user.tab();
    await waitFor(() => expect(onchange).toHaveBeenCalled());
    expect(api).toHaveBeenCalledWith("/api/settings", { method: "POST", body: { forecast_cushion: 800 } });
    const posted = vi.mocked(api).mock.invocationCallOrder[vi.mocked(api).mock.calls.findIndex(([p]) => p === "/api/settings")];
    expect(posted).toBeLessThan(onchange.mock.invocationCallOrder[0]);
    expect(screen.getByRole("dialog", { name: "Forecast settings" })).toBeInTheDocument();
  });

  it("says why a cushion wasn't saved, keeps what was typed and leaves the Overview as it was", async () => {
    vi.mocked(api).mockImplementation(async (path, opts) => {
      if (path === "/api/settings" && (opts?.body as { forecast_cushion?: unknown })?.forecast_cushion === -5) throw new Error("Enter a cushion of $0 or more");
      return path === "/api/accounts" ? accounts : {};
    });
    const onchange = vi.fn();
    const user = userEvent.setup();
    render(ForecastSettings, { label: "Everyday Checking", onchange });
    await user.click(screen.getByRole("button", { name: /^Forecast settings/ }));
    const cushion = await screen.findByLabelText("Cushion (dollars)");
    await user.clear(cushion);
    await user.type(cushion, "-5");
    await user.tab();
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Enter a cushion of $0 or more"));
    expect(cushion).toHaveAttribute("aria-invalid", "true");
    expect(cushion).toHaveValue(-5);
    expect(screen.getByText(/Not saved/)).toBeInTheDocument();
    expect(onchange).not.toHaveBeenCalled();
    expect(app.state?.forecast_cushion).toBeUndefined();
  });

  it("puts an emptied cushion back to $500", async () => {
    const user = userEvent.setup();
    app.state = { ...app.state!, forecast_cushion: 500 };
    render(ForecastSettings, { label: "Everyday Checking" });
    await user.click(screen.getByRole("button", { name: /^Forecast settings/ }));
    const cushion = await screen.findByLabelText("Cushion (dollars)");
    await user.clear(cushion);
    await user.tab();
    await waitFor(() => expect(api).toHaveBeenCalledWith("/api/settings", { method: "POST", body: { forecast_cushion: "" } }));
    await waitFor(() => expect(cushion).toHaveValue(500));
  });

  it("opens from elsewhere on Overview, with its accounts", async () => {
    render(ForecastSettings, { label: "Everyday Checking" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    openForecastSettings();
    await screen.findByRole("dialog", { name: "Forecast settings" });
    await waitFor(() => expect(screen.getByRole("option", { name: "High-Yield Savings" })).toBeInTheDocument());
  });

  it("changes the account and reloads Overview's figures without closing", async () => {
    const onchange = vi.fn();
    const user = userEvent.setup();
    render(ForecastSettings, { label: "Everyday Checking", onchange });
    await user.click(screen.getByRole("button", { name: /^Forecast settings/ }));
    await waitFor(() => expect(screen.getByRole("option", { name: "High-Yield Savings" })).toBeInTheDocument());
    await user.selectOptions(screen.getByLabelText("Primary account"), "sav");
    await waitFor(() => expect(onchange).toHaveBeenCalled());
    expect(forecastSheet.open).toBe(true);
    expect(screen.getByRole("dialog", { name: "Forecast settings" })).toBeInTheDocument();
  });

  it("has no everyday-spending setting", async () => {
    const user = userEvent.setup();
    render(ForecastSettings, { label: "Checking" });
    await user.click(screen.getByRole("button", { name: /^Forecast settings/ }));
    expect(await screen.findByLabelText("Primary account")).toBeInTheDocument();
    expect(screen.queryByText(/everyday spending/i)).not.toBeInTheDocument();
  });
});

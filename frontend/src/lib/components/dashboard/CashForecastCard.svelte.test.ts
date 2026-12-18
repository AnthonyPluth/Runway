// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/svelte";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", async (orig) => ({ ...(await orig()), api: vi.fn(() => new Promise(() => {})) }));

import { app } from "$lib/app.svelte";
import type { Overview } from "$lib/types";
import CashForecastCard from "./CashForecastCard.svelte";

Object.assign(SVGElement.prototype, { getBBox: () => ({ x: 0, y: 0, width: 0, height: 0 }) });

const dates = (n: number) => Array.from({ length: n }, (_, i) => new Date(Date.UTC(2026, 5, 15 + i)).toISOString().slice(0, 10));
const fc = (low: number, extra: Partial<Overview> = {}): Overview => ({
  today: "2026-06-15", dates: dates(3), total: [1000, 1000, low], low: { date: "2026-06-17", balance: low },
  accounts: [{ id: "a", name: "Everyday Checking", kind: "checking", balance: 1000.55, balance_date: "2026-06-15" }],
  events: [{ date: "2026-06-17", name: "Mortgage", amount: 1000 - low, kind: "recurring", key: "k", balance_after: low }], cards: [], unlinked_cards: [], warnings: [], warning_links: [], missed: [], budget: null, ...extra,
});
const show = (o: Overview, days = 90) => render(CashForecastCard, { props: { fc: o, days, shownDays: days, requested: null, failed: null, dismissed: [], setDays: vi.fn(), retry: vi.fn(), onchange: vi.fn() } });
// The status line: the status in bold, then what the balance does.
const headline = () => screen.getByText((_, el) => el?.tagName === "P" && /^(On track|Tight|Heads up) · /.test(el.textContent ?? ""));

beforeEach(() => { app.state = { connected: true, forecast_cushion: 500, setup: { bank: true, primary: true, recurring: true, budgets: true, dismissed: true } } as never; });
afterEach(cleanup);

describe("CashForecastCard", () => {
  it("reads On track with the range, Tight with the day, and Heads up when it dips below zero", () => {
    show(fc(5000));
    expect(screen.getByText("On track")).toBeInTheDocument();
    expect(screen.getByText(/stays above \$5,000 for 3 months/)).toBeInTheDocument();
    cleanup();
    show(fc(200));
    expect(screen.getByText("Tight")).toBeInTheDocument();
    expect(screen.getByText(/gets down to \$200 on Wednesday/)).toBeInTheDocument();
    cleanup();
    show(fc(-20));
    expect(screen.getByText("Heads up")).toBeInTheDocument();
    expect(screen.getByText(/dips to .\$20\.00 on Wednesday/)).toBeInTheDocument();
  });

  it("has no status line without an account in the forecast", () => {
    show(fc(0, { accounts: [], low: null, total: [], events: [] }));
    expect(screen.queryByText("On track")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "What the forecast counts" })).not.toBeInTheDocument();
  });

  it("is a card titled Cash forecast, linking to the full schedule, with the balance and its cents", () => {
    show(fc(5000));
    expect(screen.getByRole("heading", { level: 3, name: "Cash forecast" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Full schedule/ })).toHaveAttribute("href", "#transactions?view=scheduled&days=90");
    expect(screen.getByText("$1,000.55")).toHaveClass("sr-only");
  });

  it("names the length as the design does, Next 3 months", () => {
    show(fc(5000));
    expect(screen.getByRole("combobox", { name: "Forecast range" })).toHaveValue("90");
    expect(screen.getByRole("option", { name: "Next 3 months" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Next month" })).toBeInTheDocument();
  });
});

describe("CashForecastCard's status line, with a cushion of $500", () => {
  it("reads Tight when the lowest point stays above zero but under the cushion", () => {
    show(fc(300), 30);
    expect(headline()).toHaveTextContent(/^Tight · gets down to \$300 on Wednesday$/);
    expect(headline().previousElementSibling).toHaveClass("bg-warning");
  });

  it("reads On track from the cushion up", () => {
    show(fc(500), 30);
    expect(headline()).toHaveTextContent(/^On track · stays above \$500 for 1\smonth$/);
    expect(headline().previousElementSibling).toHaveClass("bg-good");
  });

  it("reads Heads up below zero", () => {
    show(fc(-40), 30);
    expect(headline()).toHaveTextContent(/^Heads up · dips to -\$40\.00 on Wednesday$/);
    expect(headline().previousElementSibling).toHaveClass("bg-destructive");
  });

  it("follows the cushion you set", () => {
    app.state = { ...app.state!, forecast_cushion: 250 };
    show(fc(300), 30);
    expect(headline()).toHaveTextContent(/^On track/);
  });
});

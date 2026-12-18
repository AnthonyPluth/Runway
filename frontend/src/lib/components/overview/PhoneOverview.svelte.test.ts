// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/svelte";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", async (orig) => ({ ...(await orig()), api: vi.fn(() => new Promise(() => {})) }));

import { app } from "$lib/app.svelte";
import type { Overview } from "$lib/types";
import { monthSpend } from "./monthSpend.svelte";
import PhoneOverview from "./PhoneOverview.svelte";

Object.assign(SVGElement.prototype, { getBBox: () => ({ x: 0, y: 0, width: 0, height: 0 }) });

const dates = (n: number) => Array.from({ length: n }, (_, i) => new Date(Date.UTC(2026, 5, 15 + i)).toISOString().slice(0, 10));
const fc = (low: number, extra: Partial<Overview> = {}): Overview => ({
  today: "2026-06-15", dates: dates(3), total: [1000, 1000, low], low: { date: "2026-06-17", balance: low },
  accounts: [{ id: "a", name: "Everyday Checking", kind: "checking", balance: 1000.55, balance_date: "2026-06-15" }],
  events: [{ date: "2026-06-17", name: "Mortgage", amount: 1000 - low, kind: "recurring", key: "k", balance_after: low }], cards: [], unlinked_cards: [], warnings: [], warning_links: [], missed: [], budget: null, ...extra,
});
const show = (o: Overview) => render(PhoneOverview, { props: { fc: o, days: 90, shownDays: 90, requested: null, failed: null, spend: monthSpend(), dismissed: [], setDays: vi.fn(), retry: vi.fn(), onchange: vi.fn() } });

beforeEach(() => { app.state = { connected: true, setup: { bank: true, primary: true, recurring: true, budgets: true, dismissed: true } } as never; });
afterEach(cleanup);

describe("PhoneOverview", () => {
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

  it("leaves the header (title, sync text, what needs attention) to the shell, keeping a heading for screen readers", () => {
    app.state = { ...app.state!, last_sync_ok: new Date().toISOString() } as never;
    show(fc(5000));
    expect(screen.queryByText(/^Synced /)).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "Dashboard" })).toHaveClass("sr-only");
  });

  it("offers a full schedule only past six items, linking to the Scheduled view", () => {
    const many = Array.from({ length: 7 }, (_, i) => ({ date: "2026-06-17", name: `B${i}`, amount: -1, kind: "recurring", key: `k${i}`, balance_after: 1 }));
    show(fc(5000, { events: many }));
    expect(screen.getByRole("link", { name: /Full schedule/ })).toHaveAttribute("href", "#transactions?view=scheduled&days=90");
  });
});

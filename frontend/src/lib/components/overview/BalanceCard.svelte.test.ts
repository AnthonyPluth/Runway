// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/svelte";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", async (orig) => ({ ...(await orig()), api: vi.fn(async () => []) }));

import { app } from "$lib/app.svelte";
import type { Overview } from "$lib/types";
import BalanceCard from "./BalanceCard.svelte";

beforeAll(() => {
  Object.assign(SVGElement.prototype, { getBBox: () => ({ x: 0, y: 0, width: 0, height: 0 }) });
});

const TODAY = "2026-10-01";
const LOW = "2026-10-14";
const fc = (low: number): Overview => ({
  today: TODAY, dates: [TODAY, LOW], total: [2000, low], low: { date: LOW, balance: low },
  accounts: [{ id: "chk", name: "Everyday Checking", kind: "checking", balance: 2000, balance_date: TODAY }],
  events: [{ date: LOW, name: "Rent", amount: low - 2000, kind: "recurring", key: "rec:1:2026-10-14", balance_after: low }],
  cards: [], warnings: [], warning_links: [],
});
const card = (low: number) => render(BalanceCard, { fc: fc(low), days: 30, shownDays: 30, setDays: () => {}, onchange: () => {} });
// The headline: the status in bold, then what the balance does.
const headline = () => screen.getByText((_, el) => el?.tagName === "P" && /^(On track|Tight|Heads up) · /.test(el.textContent ?? ""));

beforeEach(() => { app.state = { connected: true, primary_account: "chk", horizon_days: 30, forecast_cushion: 500 }; });
afterEach(cleanup);

describe("BalanceCard's headline, with a cushion of $500", () => {
  it("reads Tight when the lowest point stays above zero but under the cushion", () => {
    card(300);
    expect(headline()).toHaveTextContent(/^Tight · gets down to \$300 on Oct\s14$/);
    expect(headline()).toHaveClass("text-warning");
    expect(screen.getByTestId("balance-card").style.getPropertyValue("--chart-1")).toBe("var(--good)");   // the chart stays green
  });

  it("reads On track from the cushion up", () => {
    card(500);
    expect(headline()).toHaveTextContent(/^On track · stays above \$500 for 30\sdays$/);
    expect(headline()).toHaveClass("text-good");
  });

  it("reads Heads up below zero", () => {
    card(-40);
    expect(headline()).toHaveTextContent(/^Heads up · dips to -\$40\.00 on Oct\s14$/);
    expect(headline()).toHaveClass("text-destructive");
    expect(screen.getByTestId("balance-card").style.getPropertyValue("--chart-1")).toBe("var(--destructive)");
  });

  it("follows the cushion you set", () => {
    app.state = { ...app.state!, forecast_cushion: 250 };
    card(300);
    expect(headline()).toHaveTextContent(/^On track/);
  });
});

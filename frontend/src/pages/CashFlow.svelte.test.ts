// @vitest-environment jsdom
import { render, screen } from "@testing-library/svelte";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", () => ({ api: vi.fn(), newPage: vi.fn() }));

import { api } from "$lib/api";
import { app } from "$lib/app.svelte";
import CashFlow from "./CashFlow.svelte";

beforeEach(() => {
  vi.mocked(api).mockReset();
  vi.mocked(api).mockResolvedValue({ month: "2026-03", income: [], spending: [], total_in: 0, total_out: 0, net: 0 } as never);
});

describe("Cash Flow page", () => {
  it("asks you to connect a bank first, on every tab, keeping the heading and tabs", () => {
    app.state = { connected: false };
    for (const sub of ["", "trends", "merchants", "income", "breakdown"]) {
      const { unmount } = render(CashFlow, { sub });
      expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Cash Flow");
      expect(screen.getByRole("navigation", { name: "Cash Flow" })).toBeInTheDocument();
      expect(screen.getByText("Connect a bank to see where your money goes")).toBeInTheDocument();
      expect(screen.getByRole("link", { name: "Connect a bank" })).toHaveAttribute("href", "#accounts/connections");
      unmount();
    }
    expect(api).not.toHaveBeenCalled();
  });

  it("shows the report once a bank is connected", async () => {
    app.state = { connected: true };
    render(CashFlow);
    expect(await screen.findByText(/Nothing in/)).toBeInTheDocument();
    expect(screen.queryByText("Connect a bank to see where your money goes")).not.toBeInTheDocument();
  });

  it("names the five reports short enough for a phone's tab track", () => {
    app.state = { connected: false };
    render(CashFlow);
    expect(screen.getAllByRole("link").map((a) => a.textContent!.trim()).slice(0, 5)).toEqual(["Cash flow", "Breakdown", "Merchants", "Income", "Over time"]);
  });

  it("links each tab to its own route, the first to the page itself, and marks the one open", () => {
    app.state = { connected: false };
    render(CashFlow, { sub: "income" });
    const nav = screen.getByRole("navigation", { name: "Cash Flow" });
    expect([...nav.querySelectorAll("a")].map((a) => a.getAttribute("href"))).toEqual(
      ["#cashflow", "#cashflow/breakdown", "#cashflow/merchants", "#cashflow/income", "#cashflow/trends"]);
    expect(nav.querySelector("[aria-current=page]")).toHaveTextContent("Income");
  });

  it("opens Cash flow for a tab it doesn't know", () => {
    app.state = { connected: false };
    render(CashFlow, { sub: "nonsense" });
    expect(screen.getByRole("navigation", { name: "Cash Flow" }).querySelector("[aria-current=page]")).toHaveTextContent("Cash flow");
  });
});

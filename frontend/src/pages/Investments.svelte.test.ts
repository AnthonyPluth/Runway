// @vitest-environment jsdom
import { render, screen } from "@testing-library/svelte";
import { describe, expect, it, vi } from "vitest";

vi.mock("$lib/components/investments/InvestmentsView.svelte", async () => ({
  default: (await import("../test/InvestmentsViewStub.svelte")).default,
}));
vi.mock("$lib/components/investments/HoldingDetail.svelte", async () => ({
  default: (await import("../test/HoldingDetailStub.svelte")).default,
}));
vi.mock("$lib/components/networth/EquityView.svelte", async () => ({
  default: (await import("../test/EquityViewStub.svelte")).default,
}));
vi.mock("$lib/components/investments/RetirementSummary.svelte", async () => ({
  default: (await import("../test/RetirementSummaryStub.svelte")).default,
}));

import Investments from "./Investments.svelte";

const tabs = () => Array.from(screen.getByRole("navigation", { name: "Investments" }).querySelectorAll("a")).map((a) => [a.textContent!.trim(), a.getAttribute("href"), a.getAttribute("aria-current")]);

describe("Investments page", () => {
  it("shows its heading and the Holdings tab, above the Investments view", () => {
    render(Investments);
    expect(screen.getByRole("heading", { level: 1, name: "Investments" })).toBeInTheDocument();
    expect(tabs()).toEqual([["Holdings", "#investments", "page"], ["Equity", "#investments/equity", null], ["Retirement", "#investments/retirement", null]]);
    expect(screen.getByTestId("investments-view")).toBeInTheDocument();
    expect(screen.queryByTestId("holding-detail")).not.toBeInTheDocument();
  });

  it("opens Equity at #investments/equity, where Net worth's Equity tab was, with Holdings a tab away", () => {
    render(Investments, { sub: "equity" });
    expect(tabs()[1]).toEqual(["Equity", "#investments/equity", "page"]);
    expect(screen.getByTestId("equity-view")).toBeInTheDocument();
    expect(screen.queryByTestId("investments-view")).not.toBeInTheDocument();
  });

  it("opens Retirement at #investments/retirement, which shows the plan's headline", () => {
    render(Investments, { sub: "retirement" });
    expect(tabs()[2]).toEqual(["Retirement", "#investments/retirement", "page"]);
    expect(screen.getByTestId("retirement-summary")).toBeInTheDocument();
    expect(screen.queryByTestId("investments-view")).not.toBeInTheDocument();
  });

  it("opens Holdings for a sub-page it doesn't know", () => {
    render(Investments, { sub: "nope" });
    expect(tabs()[0]).toEqual(["Holdings", "#investments", "page"]);
    expect(screen.getByTestId("investments-view")).toBeInTheDocument();
  });

  it("shows one holding's page at #investments/holding/<id>, with the id decoded and no tabs", () => {
    render(Investments, { sub: "holding/s%2F1" });
    expect(screen.getByTestId("holding-detail")).toHaveTextContent("s/1");
    expect(screen.queryByTestId("investments-view")).not.toBeInTheDocument();
    expect(screen.queryByRole("navigation", { name: "Investments" })).not.toBeInTheDocument();
  });
});

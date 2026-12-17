// @vitest-environment jsdom
import { render, screen } from "@testing-library/svelte";
import { describe, expect, it } from "vitest";
import StackedBar from "./StackedBar.svelte";

const nw = [
  { label: "Assets", value: 520253, color: "var(--primary)" },
  { label: "Liabilities", value: 318600, color: "#5d636e" },
];

describe("StackedBar", () => {
  it.each([["narrow", "390px"], ["wide", "1280px"]])("sizes each segment by its share at a %s container", (_n, width) => {
    const { container } = render(StackedBar, { segments: nw, label: "Assets against liabilities" });
    (container as HTMLElement).style.width = width;
    const bar = screen.getByRole("img");
    expect(bar).toHaveAccessibleName("Assets against liabilities: Assets 62%, Liabilities 38%");
    const spans = bar.querySelectorAll("span");
    expect(spans).toHaveLength(2);
    expect((spans[0] as HTMLElement).style.flex).toContain("0.620");
  });
  it("leaves out empty segments and lists the rest under the bar", () => {
    render(StackedBar, {
      label: "Allocation", legend: true,
      segments: [{ label: "US stock", value: 47, color: "#6e9bff" }, { label: "Bonds", value: 15, color: "#8fb2ff" }, { label: "Cash", value: 0, color: "#5d636e" }],
    });
    expect(screen.getByRole("img").querySelectorAll("span")).toHaveLength(2);
    expect(screen.getAllByRole("listitem").map((l) => l.textContent?.trim())).toEqual(["US stock 76%", "Bonds 24%"]);
  });
  it("draws an empty bar for nothing", () => {
    render(StackedBar, { segments: [], label: "Allocation" });
    expect(screen.getByRole("img").querySelectorAll("span")).toHaveLength(0);
  });
  it("fills the whole bar when the values are fractions that sum below 1", () => {
    render(StackedBar, { label: "Allocation", segments: [{ label: "A", value: 0.47, color: "#6e9bff" }, { label: "B", value: 0.15, color: "#8fb2ff" }] });
    const grows = [...screen.getByRole("img").querySelectorAll("span")].map((s) => parseFloat((s as HTMLElement).style.flex));
    expect(grows.reduce((a, b) => a + b, 0)).toBeCloseTo(1, 5);
    expect(grows[0]).toBeCloseTo(0.758, 3);
  });
});

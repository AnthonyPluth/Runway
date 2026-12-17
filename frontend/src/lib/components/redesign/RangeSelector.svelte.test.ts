// @vitest-environment jsdom
import { render, screen } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import RangeSelector from "./RangeSelector.svelte";

describe("RangeSelector", () => {
  it.each([["narrow", "390px"], ["wide", "1280px"]])("shows the five ranges, 1Y pressed, at a %s container", (_n, width) => {
    const { container } = render(RangeSelector, { value: "1Y" });
    (container as HTMLElement).style.width = width;
    const group = screen.getByRole("group", { name: "Range" });
    expect([...group.querySelectorAll("button")].map((b) => b.textContent)).toEqual(["1M", "3M", "6M", "1Y", "All"]);
    expect(screen.getByRole("button", { name: "1Y" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "3M" })).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByRole("button", { name: "3M" })).toHaveClass("phone:min-h-11", "focus-visible:ring-2");
  });
  it("presses the one clicked and tells the page", async () => {
    const onchange = vi.fn();
    render(RangeSelector, { value: "1Y", onchange });
    await userEvent.click(screen.getByRole("button", { name: "6M" }));
    expect(screen.getByRole("button", { name: "6M" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "1Y" })).toHaveAttribute("aria-pressed", "false");
    expect(onchange).toHaveBeenCalledWith("6M");
  });
});

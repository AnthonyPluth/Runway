// @vitest-environment jsdom
import { render } from "@testing-library/svelte";
import { describe, expect, it } from "vitest";
import Amount from "./Amount.svelte";

describe("Amount", () => {
  it("shows money out with a real minus and lighter cents", () => {
    const { container } = render(Amount, { value: -86.42 });
    expect(container.textContent).toBe("−$86.42");
    expect(container.querySelector("[data-cents]")?.textContent).toBe(".42");
    expect(container.firstElementChild).not.toHaveClass("text-positive");
  });
  it("shows money in with a plus and the positive colour", () => {
    const { container } = render(Amount, { value: 3150 });
    expect(container.textContent).toBe("+$3,150.00");
    expect(container.firstElementChild).toHaveClass("text-positive");
  });
  it("leaves the colour off with inTone off, and the sign off with signed off", () => {
    const { container } = render(Amount, { value: 14820, signed: false, inTone: false });
    expect(container.textContent).toBe("$14,820.00");
    expect(container.firstElementChild).not.toHaveClass("text-positive");
  });
  it("shows whole dollars with no cents part", () => {
    const { container } = render(Amount, { value: -318600, signed: false, cents: false });
    expect(container.textContent).toBe("−$318,600");
    expect(container.querySelector("[data-cents]")).toBeNull();
  });
});

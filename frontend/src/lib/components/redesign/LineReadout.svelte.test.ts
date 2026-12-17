// @vitest-environment jsdom
import { fireEvent, render, screen } from "@testing-library/svelte";
import { describe, expect, it } from "vitest";
import LineReadout from "./LineReadout.svelte";

const values = [510000, 512400, 511200, 515900, 520253];

function box(container: HTMLElement, width: number) {
  const el = container.querySelector("div")!;
  el.getBoundingClientRect = () => ({ left: 0, top: 0, width, height: 130, right: width, bottom: 130, x: 0, y: 0, toJSON() {} });
  return el;
}

describe("LineReadout", () => {
  it.each([["narrow", 390], ["wide", 1280]])("shows the value under the pointer at a %s container", async (_n, width) => {
    const { container } = render(LineReadout, { values, label: "Net worth" });
    const el = box(container as HTMLElement, width);
    expect(screen.queryByText("$512,400")).toBeNull();
    await fireEvent.pointerMove(el, { clientX: width * 0.25 });
    expect(screen.getByText("$512,400")).toBeInTheDocument();
    expect(container.querySelector("[data-crosshair]")).not.toBeNull();
  });
  it("reads the ends past the edges and hides on leave", async () => {
    const { container } = render(LineReadout, { values, label: "Net worth" });
    const el = box(container as HTMLElement, 390);
    await fireEvent.pointerMove(el, { clientX: 999 });
    expect(screen.getByText("$520,253")).toBeInTheDocument();
    await fireEvent.pointerLeave(el);
    expect(container.querySelector("[data-readout]")).toBeNull();
  });
  it("tells a screen reader where the line starts and ends", () => {
    render(LineReadout, { values, label: "Net worth" });
    expect(screen.getByRole("img")).toHaveAccessibleName("Net worth: from $510,000 to $520,253");
  });
  it("copes with no points", () => {
    render(LineReadout, { values: [], label: "Net worth" });
    expect(screen.getByRole("img")).toHaveAccessibleName("Net worth");
  });
  it("drops the readout when the series shrinks under an active pointer", async () => {
    const { container, rerender } = render(LineReadout, { values, label: "Net worth" });
    const el = box(container as HTMLElement, 390);
    await fireEvent.pointerMove(el, { clientX: 999 });
    expect(container.querySelector("[data-readout]")).not.toBeNull();
    await rerender({ values: [510000, 512400], label: "Net worth" });
    expect(screen.queryByText("$NaN")).toBeNull();
    expect(container.querySelector("[data-readout]")).toBeNull();
    await rerender({ values: [], label: "Net worth" });
    expect(container.querySelector("[data-crosshair]")).toBeNull();
  });
});

// @vitest-environment jsdom
import { fireEvent, render, screen } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import LineReadout from "./LineReadout.svelte";

const values = [510000, 512400, 511200, 515900, 520253];
const points = ["Day 1", "Day 2", "Day 3", "Day 4", "Day 5"];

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
  it("shows the selected date beside the value, from the pointer and the keyboard", async () => {
    const { container } = render(LineReadout, { values, label: "Net worth", points });
    const el = box(container as HTMLElement, 390);
    expect(container.querySelector("[data-readout]")).toBeNull();
    await fireEvent.pointerMove(el, { clientX: 390 * 0.25 });
    expect(container.querySelector("[data-readout]")).toHaveTextContent("Day 2 $512,400");
    await fireEvent.pointerLeave(el);
    screen.getByRole("slider").focus();
    await userEvent.keyboard("{Home}");
    expect(container.querySelector("[data-readout-date]")).toHaveTextContent("Day 1");
  });
  it("reads out the full points but shows the shorter tags beside the value", async () => {
    const { container } = render(LineReadout, { values, label: "Net worth", points, tags: ["D1", "D2", "D3", "D4", "D5"] });
    screen.getByRole("slider").focus();
    await userEvent.keyboard("{Home}");
    expect(container.querySelector("[data-readout-date]")).toHaveTextContent("D1");
    expect(screen.getByRole("slider")).toHaveAttribute("aria-valuetext", "Day 1: $510,000");
  });
  it("shows only the value when it has no points", async () => {
    const { container } = render(LineReadout, { values, label: "Net worth" });
    await fireEvent.pointerMove(box(container as HTMLElement, 390), { clientX: 0 });
    expect(container.querySelector("[data-readout-date]")).toBeNull();
  });
  it("tells a screen reader where the line starts and ends", () => {
    render(LineReadout, { values, label: "Net worth" });
    expect(screen.getByRole("slider")).toHaveAccessibleName("Net worth: from $510,000 to $520,253");
  });
  it("names the ends' points when it has them", () => {
    render(LineReadout, { values, label: "Net worth", points });
    expect(screen.getByRole("slider")).toHaveAccessibleName("Net worth: from $510,000 on Day 1 to $520,253 on Day 5");
    expect(screen.getByRole("slider")).toHaveAttribute("aria-valuetext", "Day 5: $520,253");
  });
  it("steps through the values from the keyboard, reading each out", async () => {
    const { container } = render(LineReadout, { values, label: "Net worth", points });
    const chart = screen.getByRole("slider");
    expect(chart).toHaveAttribute("tabindex", "0");
    expect(chart).toHaveAttribute("aria-valuemin", "0");
    expect(chart).toHaveAttribute("aria-valuemax", "4");
    expect(chart).toHaveAttribute("aria-valuenow", "4");
    chart.focus();
    await userEvent.keyboard("{ArrowLeft}");
    expect(chart).toHaveAttribute("aria-valuenow", "3");
    expect(chart).toHaveAttribute("aria-valuetext", "Day 4: $515,900");
    expect(container.querySelector("[data-readout]")).toHaveTextContent("$515,900");
    expect(container.querySelector("[data-crosshair]")).not.toBeNull();
    await userEvent.keyboard("{Home}");
    expect(chart).toHaveAttribute("aria-valuetext", "Day 1: $510,000");
    await userEvent.keyboard("{ArrowLeft}");
    expect(chart).toHaveAttribute("aria-valuenow", "0");
    await userEvent.keyboard("{ArrowUp}{ArrowRight}");
    expect(chart).toHaveAttribute("aria-valuetext", "Day 3: $511,200");
    await userEvent.keyboard("{End}");
    expect(chart).toHaveAttribute("aria-valuenow", "4");
    await userEvent.keyboard("{Escape}");
    expect(container.querySelector("[data-readout]")).toBeNull();
  });
  it("jumps a tenth of a long line with Shift, and puts the readout away when focus leaves", async () => {
    const long = Array.from({ length: 40 }, (_, i) => 1000 + i);
    const { container } = render(LineReadout, { values: long, label: "Net worth" });
    const chart = screen.getByRole("slider");
    chart.focus();
    await userEvent.keyboard("{Shift>}{ArrowLeft}{/Shift}");
    expect(chart).toHaveAttribute("aria-valuenow", "35");
    expect(chart).toHaveAttribute("aria-valuetext", "$1,035");
    await userEvent.tab();
    expect(container.querySelector("[data-readout]")).toBeNull();
  });
  it("copes with no points", () => {
    render(LineReadout, { values: [], label: "Net worth" });
    expect(screen.getByRole("img")).toHaveAccessibleName("Net worth");
    expect(screen.queryByRole("slider")).toBeNull();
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

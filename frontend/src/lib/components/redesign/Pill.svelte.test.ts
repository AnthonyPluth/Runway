// @vitest-environment jsdom
import { render, screen } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { createRawSnippet } from "svelte";
import { describe, expect, it, vi } from "vitest";
import Pill from "./Pill.svelte";

const text = (t: string) => createRawSnippet(() => ({ render: () => `<span>${t}</span>` }));

describe("Pill", () => {
  it.each([["narrow", "390px"], ["wide", "1280px"]])("shows a dot and the text in the attention amber at a %s container", (_n, width) => {
    const { container } = render(Pill, { children: text("6 need attention") });
    (container as HTMLElement).style.width = width;
    const pill = screen.getByText("6 need attention").parentElement!;
    expect(pill).toHaveClass("text-warning");
    expect(pill.querySelector("[aria-hidden]")).not.toBeNull();
  });
  it("is a button when given a handler", async () => {
    const onclick = vi.fn();
    render(Pill, { children: text("6 need attention"), onclick });
    const b = screen.getByRole("button", { name: "6 need attention" });
    expect(b).toHaveClass("phone:min-h-11", "focus-visible:ring-2");
    await userEvent.click(b);
    expect(onclick).toHaveBeenCalledOnce();
  });
  it("can be quiet", () => {
    render(Pill, { tone: "quiet", children: text("Synced") });
    expect(screen.getByText("Synced").parentElement).not.toHaveClass("text-warning");
  });
});

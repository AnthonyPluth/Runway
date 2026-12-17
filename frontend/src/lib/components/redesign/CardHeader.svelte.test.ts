// @vitest-environment jsdom
import { render, screen } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import CardHeader from "./CardHeader.svelte";

describe("CardHeader", () => {
  it.each([["narrow", "390px"], ["wide", "1280px"]])("shows the title and a See all link at a %s container", (_n, width) => {
    const { container } = render(CardHeader, { title: "Recent transactions", href: "/transactions" });
    (container as HTMLElement).style.width = width;
    expect(screen.getByRole("heading", { name: "Recent transactions" })).toHaveClass("truncate");
    const link = screen.getByRole("link", { name: "See all" });
    expect(link).toHaveAttribute("href", "/transactions");
    expect(link).toHaveClass("min-h-11", "focus-visible:ring-2");
  });
  it("is a button when given an action", async () => {
    const onaction = vi.fn();
    render(CardHeader, { title: "Net worth", link: "Accounts", onaction });
    await userEvent.click(screen.getByRole("button", { name: "Accounts" }));
    expect(onaction).toHaveBeenCalledOnce();
  });
  it("is just the title with no link or action", () => {
    render(CardHeader, { title: "Allocation" });
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
  });
});

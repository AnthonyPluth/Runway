// @vitest-environment jsdom
import { render, screen } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import Coffee from "@lucide/svelte/icons/coffee";
import { describe, expect, it, vi } from "vitest";
import Row from "./Row.svelte";

describe("Row", () => {
  it.each([["narrow", "390px"], ["wide", "1280px"]])("shows two lines and a minus amount at a %s container", (_n, width) => {
    const { container } = render(Row, { icon: Coffee, title: "Corner Cafe", sub: "Dining out", amount: -6.75, href: "/transactions" });
    (container as HTMLElement).style.width = width;
    const row = screen.getByRole("link");
    expect(row).toHaveTextContent("Corner Cafe");
    expect(row).toHaveTextContent("Dining out");
    expect(row).toHaveTextContent("−$6.75");
    expect(row.querySelector("[data-money-in]")).toBeNull();
    expect(screen.getByText("Corner Cafe")).toHaveClass("truncate");
    expect(row).toHaveClass("min-h-12", "focus-visible:ring-2");
  });
  it("shows money in with a plus, in the positive colour", () => {
    render(Row, { title: "Paycheck · Acme Robotics", sub: "Paycheck", amount: 3150 });
    expect(screen.getByText("+$3,150", { exact: false }).closest("[data-money-in]")).not.toBeNull();
  });
  it("shows a plain total in whole dollars, with no sign or green", () => {
    render(Row, { title: "Keystone Home Loans", sub: "1 transaction", amount: 2140.4, plain: true });
    expect(screen.getByText("$2,140")).toBeInTheDocument();
    expect(document.querySelector("[data-money-in]")).toBeNull();
  });
  it("is a button when given a handler", async () => {
    const onclick = vi.fn();
    render(Row, { title: "Target", amount: -86.42, onclick });
    await userEvent.click(screen.getByRole("button"));
    expect(onclick).toHaveBeenCalledOnce();
  });
  it("leaves out the amount and second line when there are none", () => {
    const { container } = render(Row, { title: "Mortgage" });
    expect(container.textContent?.trim()).toBe("Mortgage");
    expect(container.querySelector("[data-money-in]")).toBeNull();
  });
});

// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { app } from "$lib/app.svelte";
import { viewport } from "$lib/phone.svelte";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", () => ({ api: vi.fn().mockResolvedValue({}), newPage: vi.fn() }));

import Upcoming from "./Upcoming.svelte";
import type { UpcomingEvent } from "./types";

const events = (n: number): UpcomingEvent[] => Array.from({ length: n }, (_, i) => ({
  date: `2026-03-${10 + i}`, name: `Bill ${i + 1}`, amount: -10, kind: "recurring", key: `k${i}`, balance_after: 100, account_id: "a1", account: "Checking",
}) as UpcomingEvent);

const width = (wide: boolean) => vi.spyOn(window, "matchMedia").mockImplementation((q) => ({
  matches: wide, media: q, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, onchange: null, dispatchEvent: () => false,
}) as MediaQueryList);

describe("Upcoming on a phone", () => {
  afterEach(() => { cleanup(); viewport.phone = false; });

  it("is collapsed to 'Upcoming · N' and opens with Show", async () => {
    viewport.phone = true;
    render(Upcoming, { props: { onchanged: vi.fn(), events: events(6) } });
    const toggle = screen.getByRole("button", { name: "Show upcoming, 6" });
    expect(screen.getByText("Upcoming · 6")).toBeInTheDocument();
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("Bill 1")).not.toBeInTheDocument();
    await userEvent.click(toggle);
    expect(screen.getByRole("button", { name: "Hide upcoming, 6" })).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("Bill 1")).toBeInTheDocument();
  });

  it("stays open when the events load again", async () => {
    viewport.phone = true;
    const view = render(Upcoming, { props: { onchanged: vi.fn(), events: events(6) } });
    await userEvent.click(screen.getByRole("button", { name: "Show upcoming, 6" }));
    await view.rerender({ onchanged: vi.fn(), events: events(5) });
    expect(screen.getByRole("button", { name: "Hide upcoming, 5" })).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("Bill 1")).toBeInTheDocument();
  });
});

describe("Upcoming", () => {
  it("shows 4 items on a narrow screen and offers the rest", () => {
    width(false);
    render(Upcoming, { props: { onchanged: vi.fn(), events: events(6) } });
    expect(screen.getByText("Bill 4")).toBeInTheDocument();
    expect(screen.queryByText("Bill 5")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Show all 6/ })).toBeInTheDocument();
  });

  it("collapses to the first 3 on desktop", () => {
    width(true);
    render(Upcoming, { props: { onchanged: vi.fn(), events: events(6) } });
    expect(screen.getByText("Bill 3")).toBeInTheDocument();
    expect(screen.queryByText("Bill 4")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Show all 6/ })).toBeInTheDocument();
  });

  it("shows no bank badge or category emoji on its rows, and says the account only in the day's balance line", () => {
    width(false);
    app.state = { connected: true, brands: { a1: { institution: "Chase", initial: "C" } } } as typeof app.state;
    const { container } = render(Upcoming, { props: { onchanged: vi.fn(), events: events(1) } });
    expect(container.querySelector("[data-account-badge]")).toBeNull();
    expect(screen.getByText("projected balance $100.00")).toBeInTheDocument();
    expect(screen.getAllByText(/^Checking/).length).toBe(1);
    app.state = null;
  });
});

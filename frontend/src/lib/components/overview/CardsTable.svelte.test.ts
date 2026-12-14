// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", async (orig) => ({ ...(await orig()), api: vi.fn().mockResolvedValue({}) }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));

import { api } from "$lib/api";
import { isoDay } from "$lib/format";
import type { CardSummary } from "$lib/types";
import CardsTable from "./CardsTable.svelte";

const soon = isoDay(new Date(Date.now() + 2 * 864e5));
const card = (extra: Partial<CardSummary> = {}) => ({ id: "c1", name: "Rewards Visa", owed_now: 1342.18, remaining: 723.76, due_date: soon, last_close: "2026-03-01",
  statement_balance: 723.76, statement_key: "stmt:c1", payment: 723.76, pay_mode: "full", ...extra }) as CardSummary;
const show = (cards: CardSummary[]) => render(CardsTable, { props: { cards, variant: "phone", onchanged: vi.fn() } });

beforeEach(() => { vi.mocked(api).mockClear(); });
afterEach(cleanup);

describe("CardsTable, phone variant", () => {
  it("says when it's due and the balance, never in amber, with the cents of the amount muted", () => {
    const { container } = show([card()]);
    expect(screen.getByText(/Due /)).toBeInTheDocument();
    expect(container.textContent).toMatch(/balance\s\$1,342\.18/);
    expect(container.querySelector(".text-warning")).toBeNull();
    expect(screen.getByRole("button", { name: /\$723\.76/ }).querySelector(".text-muted-foreground")).toHaveTextContent(".76");
  });

  it("reads Paid in green for a card with nothing left on its statement", () => {
    show([card({ remaining: 0, owed_now: 50 })]);
    expect(screen.getByText("Paid")).toHaveClass("text-good");
  });

  it("corrects the amount due when it's tapped", async () => {
    show([card()]);
    await userEvent.click(screen.getByRole("button", { name: /\$723\.76/ }));
    const input = screen.getByLabelText("Amount due");
    await userEvent.clear(input); await userEvent.type(input, "700{Enter}");
    expect(api).toHaveBeenCalledWith("/api/overrides", { method: "POST", body: { key: "stmt:c1", amount: 700 } });
  });
});

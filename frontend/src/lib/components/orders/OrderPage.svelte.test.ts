// @vitest-environment jsdom
import { render, screen, waitFor } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", () => ({ api: vi.fn(), newPage: vi.fn(), session: {} }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));

import { api } from "$lib/api";
import { route } from "$lib/app.svelte";
import PhoneHeader from "$lib/components/shell/PhoneHeader.svelte";
import { viewport } from "$lib/phone.svelte";
import OrderPage from "./OrderPage.svelte";
import { closeOrder, openOrder, orderId } from "./orderPage.svelte";

const order = { id: "costco:77", retailer: "costco", channel: "store", order_number: "77", placed: "2026-09-26", total: 10, details: 1,
  url: "https://www.costco.com", items: [], charges: [] };
const goTo = (query: string) => { route.page = "setup"; route.sub = "services"; route.query = query; };

beforeEach(() => { vi.mocked(api).mockReset().mockResolvedValue(order as never); goTo(""); window.scrollTo = vi.fn(); });
afterEach(() => { viewport.phone = false; goTo(""); });

describe("an order's page", () => {
  it("is Settings › Services' address with the order in it, and nothing elsewhere", () => {
    goTo("order=costco%3A77");
    expect(orderId()).toBe("costco:77");
    route.sub = "rules";
    expect(orderId()).toBe("");
  });

  it("is a sheet titled Order on a computer, closed by its button", async () => {
    goTo("order=costco%3A77");
    render(OrderPage);
    expect(await screen.findByRole("dialog", { name: "Order" })).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "Costco" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Close" }));
    await waitFor(() => expect(location.hash).toBe("#setup/services"));
  });

  it("is a page on a phone, headed Order with a way back to Settings", async () => {
    viewport.phone = true;
    openOrder("costco:77");
    goTo("order=costco%3A77");
    const back = vi.spyOn(history, "back").mockImplementation(() => {});
    render(PhoneHeader);
    render(OrderPage);
    expect(await screen.findByRole("heading", { name: "Costco" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByTestId("page-title")).toHaveTextContent("Order");
    await userEvent.click(screen.getByRole("button", { name: "Back to Settings" }));
    expect(back).toHaveBeenCalled();
    goTo("");
    await waitFor(() => expect(screen.queryByRole("heading", { name: "Costco" })).not.toBeInTheDocument());
    back.mockRestore();
  });

  it("has nothing to close when no order is open", () => {
    const back = vi.spyOn(history, "back");
    closeOrder();
    expect(back).not.toHaveBeenCalled();
    back.mockRestore();
  });
});

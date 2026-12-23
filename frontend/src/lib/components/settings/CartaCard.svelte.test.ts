// @vitest-environment jsdom
import { render, screen, waitFor } from "@testing-library/svelte";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", async (orig) => ({ ...(await orig()), api: vi.fn() }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));

import { api } from "$lib/api";
import userEvent from "@testing-library/user-event";
import { toast } from "svelte-sonner";
import CartaCard from "./CartaCard.svelte";

const carta = (over: object) => ({ carta: { env: "production", has_secret: false, connected: false, ...over } });

beforeEach(() => { vi.mocked(api).mockReset(); vi.mocked(toast.success).mockReset(); });

describe("Carta's row", () => {
  it("says when it was last read, and whether Runway for iPhone read it", async () => {
    vi.mocked(api).mockResolvedValue(carta({ web_last: "2024-03-07", web_via: "app" }) as never);
    const { unmount } = render(CartaCard);
    expect((await screen.findByText(/last read/)).textContent).toMatch(/last read Mar\s7 with Runway for iPhone/);
    unmount();
    vi.mocked(api).mockResolvedValue(carta({ web_last: "2024-03-07", web_via: null }) as never);
    render(CartaCard);
    const line = (await screen.findByText(/last read/)).textContent!;
    expect(line).toMatch(/last read Mar\s7/);
    expect(line).not.toContain("Runway for iPhone");
  });

  it("says when it hasn't been read", async () => {
    vi.mocked(api).mockResolvedValue(carta({}) as never);
    render(CartaCard);
    expect(await screen.findByText(/not read yet/)).toBeInTheDocument();
  });
});

describe("Carta's API", () => {
  const withSync = (card: object, reply: object) => vi.mocked(api).mockImplementation((async (path: string) =>
    path === "/api/carta/sync" ? reply : carta(card)) as never);

  it("shows what to know about its environment, in a muted line", async () => {
    withSync({ env: "playground", connected: true, note: "Playground reads Carta's sample data and doesn't save it." }, {});
    render(CartaCard);
    const note = await screen.findByTestId("carta-note");
    expect(note).toHaveTextContent("Playground reads Carta's sample data and doesn't save it.");
    expect(note).toHaveClass("text-muted-foreground");
  });

  it("shows no line when there's nothing to know", async () => {
    withSync({ env: "production", connected: true, note: null }, {});
    render(CartaCard);
    await screen.findByText(/Connected/);
    expect(screen.queryByTestId("carta-note")).not.toBeInTheDocument();
  });

  it("counts what Sync now saved", async () => {
    withSync({ connected: true }, { companies: 1, grants: 2, saved: true });
    render(CartaCard);
    await userEvent.setup().click(await screen.findByRole("button", { name: "Sync now" }));
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Carta: 1 company, 2 grants"));
  });

  it("says a read that saved nothing was a test read", async () => {
    withSync({ env: "playground", connected: true }, { companies: 1, grants: 2, saved: false });
    render(CartaCard);
    await userEvent.setup().click(await screen.findByRole("button", { name: "Sync now" }));
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Carta test read: 1 company, 2 grants (not saved)"));
  });
});

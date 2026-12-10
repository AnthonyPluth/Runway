// @vitest-environment jsdom
import { render, screen } from "@testing-library/svelte";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", async (orig) => ({ ...(await orig()), api: vi.fn() }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));

import { api } from "$lib/api";
import CartaCard from "./CartaCard.svelte";

const carta = (over: object) => ({ carta: { env: "production", has_secret: false, connected: false, ...over } });

beforeEach(() => { vi.mocked(api).mockReset(); });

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

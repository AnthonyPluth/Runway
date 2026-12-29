// @vitest-environment jsdom
import { render, screen, waitFor } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", async (orig) => ({ ...(await orig()), api: vi.fn() }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn(), warning: vi.fn() }) }));
vi.mock("$lib/app.svelte", () => ({ app: { state: {}, version: 0, lookupServed: true }, refreshState: vi.fn() }));

import { api } from "$lib/api";
import type { SavedKeys } from "$lib/api-types";
import { toast } from "svelte-sonner";
import OptionalServices from "./OptionalServices.svelte";
import SavedKeysCard from "./SavedKeysCard.svelte";

const keys = (over: Partial<SavedKeys> = {}): SavedKeys => ({ copies: 0, different: 0, only_here: [],
  failing: { realie: null, finnhub: null, logodev: null, logodev_name: null }, ...over });
const show = (over: Partial<SavedKeys>) => render(SavedKeysCard, { keys: keys(over), onremoved: vi.fn() });
// The card's sentences: its heading and paragraphs, without the button's label.
const text = () => [...document.querySelectorAll("section h2, section p")].map((e) => e.textContent!.replace(/\s+/g, " ").trim());

beforeEach(() => { vi.mocked(api).mockReset(); for (const f of [toast.success, toast.error]) vi.mocked(f).mockReset(); });

describe("Keys still saved in Runway", () => {
  it("counts the copies, with nothing about different ones when there are none", () => {
    show({ copies: 9 });
    expect(text()).toEqual(["Keys still saved in Runway", "9 are also set outside Runway, so these copies aren’t used."]);
    expect(screen.getByRole("button", { name: "Remove copies" })).toBeInTheDocument();
  });

  it("adds how many hold another value", () => {
    show({ copies: 9, different: 2 });
    expect(text()).toContain("9 are also set outside Runway, so these copies aren’t used. 2 are different from the ones set outside.");
  });

  it("names the keys saved only here, with how to move them and nothing to remove", () => {
    show({ only_here: ["Finnhub API key", "Realie API key"] });
    expect(text()).toEqual(["Keys still saved in Runway", "2 are only here: Finnhub API key and Realie API key. Runway still uses them. How to move them"]);
    expect(screen.getByRole("link", { name: "How to move them" })).toHaveAttribute("href",
      "https://anthonypluth.github.io/Runway/start/docker/#moving-keys-out-of-settings");
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("says one key as one", () => {
    show({ copies: 1, different: 1, only_here: ["Plaid secret"] });
    expect(text()).toEqual(["Keys still saved in Runway", "1 is also set outside Runway, so this copy isn’t used. 1 is different from the one set outside.",
      "1 is only here: Plaid secret. Runway still uses it. How to move it"]);
  });
});

describe("Remove copies", () => {
  // Settings → Services with what Runway answers; `remove` is what the removal does.
  function serve(remove: () => unknown) {
    let left = keys({ copies: 9, only_here: ["Finnhub API key"] });
    vi.mocked(api).mockImplementation((async (path: string, o?: { method?: string }) => {
      if (path === "/api/settings/keys/remove" && o?.method === "POST") { const r = remove(); left = { ...left, copies: 0 }; return r; }
      if (path === "/api/settings/keys") return left;
      if (path === "/api/mailboxes") return { configured: false, mailboxes: [] };
      if (path === "/api/storelookup") return { on: false, ready: false, missing: ["MAPKIT_TEAM_ID"], problems: [] };
      throw new Error("not here");
    }) as never);
    render(OptionalServices);
  }
  const removals = () => vi.mocked(api).mock.calls.filter(([p]) => p === "/api/settings/keys/remove");

  it("asks first, then says how many went, and leaves the ones that are only here", async () => {
    serve(() => ({ removed: 9 }));
    const button = await screen.findByRole("button", { name: /Remove copies/ });
    await userEvent.click(button);
    expect(removals()).toHaveLength(0);
    expect(button).toHaveTextContent("Remove 9?");
    await userEvent.click(button);
    expect(removals()).toHaveLength(1);
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Removed 9 copies."));
    await waitFor(() => expect(screen.queryByRole("button", { name: /Remove/ })).toBeNull());
    expect(document.querySelector("section")).toHaveTextContent("1 is only here: Finnhub API key.");
  });

  it("shows why it failed and keeps the card up", async () => {
    vi.mocked(toast.error).mockReset();
    serve(() => { throw new Error("The database is busy"); });
    const button = await screen.findByRole("button", { name: /Remove copies/ });
    await userEvent.click(button);
    await userEvent.click(button);
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("The database is busy"));
    expect(toast.success).not.toHaveBeenCalled();
    expect(document.querySelector("section")).toHaveTextContent("9 are also set outside Runway, so these copies aren’t used.");
    await waitFor(() => expect(screen.getByRole("button", { name: /Remove/ })).toBeEnabled());
  });
});

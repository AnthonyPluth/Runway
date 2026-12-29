// @vitest-environment jsdom
import { render, screen, waitFor, within } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", () => ({ api: vi.fn(), newPage: vi.fn() }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));
vi.mock("$lib/app.svelte", () => ({ app: { state: {}, version: 0, lookupServed: true as boolean | null }, reload: vi.fn(), refreshState: vi.fn(async () => {}) }));

import { api } from "$lib/api";
import { app, refreshState } from "$lib/app.svelte";
import { toast } from "svelte-sonner";
import StoreLookupCard from "./StoreLookupCard.svelte";

const KEYS = ["MAPKIT_TEAM_ID", "MAPKIT_KEY_ID", "MAPKIT_PRIVATE_KEY"];
interface Status { on: boolean; ready: boolean; missing: string[]; problems: string[] }
let saved: Status;
const posts = () => vi.mocked(api).mock.calls.filter((c) => c[0] === "/api/storelookup/settings").map((c) => (c[1] as { body: unknown }).body);
const row = () => screen.queryByText("Store lookup")?.closest("details") ?? null;

beforeEach(() => {
  app.lookupServed = true;
  vi.mocked(api).mockReset(); vi.mocked(refreshState).mockClear(); vi.mocked(toast.error).mockClear(); vi.mocked(toast.success).mockClear();
  saved = { on: false, ready: false, missing: [], problems: [] };
  vi.mocked(api).mockImplementation((async (path: string, o?: { body?: Record<string, unknown> }) => {
    if (path === "/api/storelookup/settings") {
      saved.on = !!o!.body!.on;
      saved.ready = saved.on && !saved.missing.length && !saved.problems.length;
    } else if (path !== "/api/storelookup") throw new Error(`unexpected ${path}`);
    return { ...saved };
  }) as never);
});

async function open() {
  render(StoreLookupCard);
  const details = (await screen.findByText("Store lookup")).closest("details")!;
  details.open = true;
  await screen.findByRole("switch");
  return details;
}

describe("Settings › Services, Store lookup", () => {
  it("has no row while it's off and a key isn't set", async () => {
    saved.missing = KEYS;
    render(StoreLookupCard);
    await waitFor(() => expect(api).toHaveBeenCalledWith("/api/storelookup"));
    await Promise.resolve();
    expect(row()).toBeNull();
    saved.missing = [KEYS[2]];
    render(StoreLookupCard);
    await waitFor(() => expect(api).toHaveBeenCalledTimes(2));
    await Promise.resolve();
    expect(row()).toBeNull();
  });

  it("is a closed New row, Off, once all three keys are set, that opens to the switch, Apple Maps and the note", async () => {
    render(StoreLookupCard);
    const card = (await screen.findByText("Store lookup")).closest("details")!;
    expect(card.open).toBe(false);
    expect(within(card.querySelector("summary")!).getByText("New")).toBeInTheDocument();
    expect(card.querySelector("summary [data-status]")).toHaveTextContent("Off");
    const sw = screen.getByRole("switch", { name: "Find the store I’m in for Which card?" });
    expect(sw).toHaveAttribute("aria-checked", "false");
    expect(sw).toHaveAccessibleDescription("Off. Which card? never asks for your location.");
    expect(within(card).getByText("Provider").nextElementSibling).toHaveTextContent("Apple Maps");
    expect(card.querySelector("input, select, textarea")).toBeNull();   // the keys are set outside Runway
    expect(screen.getByText("Your location goes from your phone straight to Apple Maps to find nearby stores. Runway doesn’t see or save it.")).toBeInTheDocument();
  });

  it("turns the lookup on with the switch", async () => {
    const card = await open();
    await userEvent.click(screen.getByRole("switch"));
    expect(posts()).toEqual([{ on: true }]);
    await waitFor(() => expect(screen.getByRole("switch")).toHaveAttribute("aria-checked", "true"));
    expect(screen.getByRole("switch")).toHaveAccessibleDescription("On. Which card? offers to find the store.");
    expect(card.querySelector("summary [data-status]")).toHaveTextContent("On");
    expect(refreshState).toHaveBeenCalled();   // Which card? learns of it from Runway's state
  });

  it("keeps its row while it's on and a key is missing, Not set, naming the variable, and can be switched off", async () => {
    saved = { on: true, ready: false, missing: [KEYS[2]], problems: [] };
    const card = await open();
    expect(card.querySelector("summary [data-status]")).toHaveTextContent("Not set");
    expect(screen.getByRole("switch")).toHaveAccessibleDescription("On, but a key is missing.");
    expect(card).toHaveTextContent("Store lookup needs MAPKIT_PRIVATE_KEY.");
    await userEvent.click(screen.getByRole("switch"));
    expect(posts()).toEqual([{ on: false }]);
    await waitFor(() => expect(row()).toBeNull());
  });

  it("needs attention, and says which variable, when a key can't be used", async () => {
    saved.problems = ["MAPKIT_TEAM_ID isn’t used. It must be 10 letters and digits."];
    const card = await open();
    expect(card.querySelector("summary [data-status]")).toHaveTextContent("Needs attention");
    expect(within(card).getByText("MAPKIT_TEAM_ID isn’t used. It must be 10 letters and digits.")).toBeInTheDocument();
  });

  it("switched on with all three set on a page served before the lookup was on, says to reload", async () => {
    app.lookupServed = false;
    saved = { on: true, ready: true, missing: [], problems: [] };
    await open();
    expect(screen.getByRole("switch")).toHaveAccessibleDescription("On. Reload Runway to start using it.");
  });

  it("says a key is missing before it says to reload, when both apply", async () => {
    app.lookupServed = false;
    saved = { on: true, ready: false, missing: [KEYS[1]], problems: [] };
    await open();
    expect(screen.getByRole("switch")).toHaveAccessibleDescription("On, but a key is missing.");
  });

  it("with a page served with the lookup on and all three set, keeps the working line; the off line is unchanged", async () => {
    saved = { on: true, ready: true, missing: [], problems: [] };
    await open();
    expect(screen.getByRole("switch")).toHaveAccessibleDescription("On. Which card? offers to find the store.");
    await userEvent.click(screen.getByRole("switch"));
    await waitFor(() => expect(screen.getByRole("switch")).toHaveAccessibleDescription("Off. Which card? never asks for your location."));
  });

  it("says so when its settings don't load, and loads on Retry", async () => {
    vi.mocked(api).mockRejectedValueOnce(new Error("Can’t reach Runway."));
    render(StoreLookupCard);
    expect(await screen.findByText(/Couldn’t load the store lookup’s settings: Can’t reach Runway\./)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Retry", hidden: true }));
    expect(await screen.findByRole("switch", { hidden: true })).toBeInTheDocument();
    expect(screen.queryByText(/Couldn’t load/)).toBeNull();
  });
});

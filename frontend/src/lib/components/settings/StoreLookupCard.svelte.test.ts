// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor, within } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", () => ({ api: vi.fn(), newPage: vi.fn() }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));
vi.mock("$lib/app.svelte", () => ({ app: { state: {}, version: 0, lookupServed: true as boolean | null }, reload: vi.fn(), refreshState: vi.fn(async () => {}) }));

import { api } from "$lib/api";
import { app, refreshState } from "$lib/app.svelte";
import { toast } from "svelte-sonner";
import StoreLookupCard from "./StoreLookupCard.svelte";

// Made-up credentials: Apple's IDs are 10 letters and digits; the key is never a real one.
interface Status { on: boolean; team_id: string | null; key_id: string | null; key_saved: boolean; ready: boolean }
let saved: Status;
const posts = () => vi.mocked(api).mock.calls.filter((c) => c[0] === "/api/storelookup/settings").map((c) => (c[1] as { body: unknown }).body);

beforeEach(() => {
  app.lookupServed = true;
  vi.mocked(api).mockReset(); vi.mocked(refreshState).mockClear(); vi.mocked(toast.error).mockClear(); vi.mocked(toast.success).mockClear();
  saved = { on: false, team_id: null, key_id: null, key_saved: false, ready: false };
  vi.mocked(api).mockImplementation((async (path: string, o?: { body?: Record<string, unknown> }) => {
    if (path === "/api/storelookup") return { ...saved };
    if (path === "/api/storelookup/settings") {
      const b = o!.body!;
      if (typeof b.private_key === "string" && !b.private_key.includes("PRIVATE KEY")) throw new Error("That isn't a Maps private key.");
      if ("on" in b) saved.on = !!b.on;
      if ("team_id" in b) saved.team_id = String(b.team_id).trim().toUpperCase() || null;
      if ("key_id" in b) saved.key_id = String(b.key_id) || null;
      if ("private_key" in b) saved.key_saved = true;
      if (b.clear_key) saved.key_saved = false;
      saved.ready = saved.on && !!saved.team_id && !!saved.key_id && saved.key_saved;
      return { ...saved };
    }
    throw new Error(`unexpected ${path}`);
  }) as never);
});

async function open() {
  render(StoreLookupCard);
  const details = screen.getByText("Store lookup").closest("details")!;
  expect(details.open).toBe(false);
  await fireEvent.click(details.querySelector("summary")!);
  details.open = true;
  await screen.findByRole("switch");
  return details;
}

describe("Settings › Services, Store lookup", () => {
  it("is a New row, off and Not set to start with, that opens to the switch, Apple Maps, the key's fields and the note", async () => {
    const card = await open();
    expect(within(card.querySelector("summary")!).getByText("New")).toBeInTheDocument();
    expect(card.querySelector("summary [data-status]")).toHaveTextContent("Not set");
    const sw = screen.getByRole("switch", { name: "Find the store I’m in for Which card?" });
    expect(sw).toHaveAttribute("aria-checked", "false");
    expect(sw).toHaveAccessibleDescription("Off. Which card? never asks for your location.");
    expect(within(card).getByText("Provider").nextElementSibling).toHaveTextContent("Apple Maps");
    expect(screen.getByLabelText("Team ID")).toHaveValue("");
    expect(screen.getByLabelText("Key ID")).toHaveValue("");
    expect(screen.getByLabelText("Private key")).toHaveAttribute("type", "password");
    expect(screen.getByText("Your location goes from your phone straight to Apple Maps to find nearby stores. Runway doesn’t see or save it.")).toBeInTheDocument();
  });

  it("saves each field as you leave it, the key never coming back, and turns the lookup on with the switch", async () => {
    const card = await open();
    await userEvent.type(screen.getByLabelText("Team ID"), "A1B2C3D4E5{Enter}");
    await waitFor(() => expect(posts()).toContainEqual({ team_id: "A1B2C3D4E5" }));
    await userEvent.type(screen.getByLabelText("Key ID"), "F6G7H8I9J0{Enter}");
    await waitFor(() => expect(posts()).toContainEqual({ key_id: "F6G7H8I9J0" }));
    const key = "-----BEGIN PRIVATE KEY-----made-up-----END PRIVATE KEY-----";
    await userEvent.type(screen.getByLabelText("Private key"), `${key}{Enter}`);
    await waitFor(() => expect(posts()).toContainEqual({ private_key: key }));
    await waitFor(() => expect(screen.getByLabelText("Private key")).toHaveValue(""));
    expect(screen.getByLabelText("Private key")).toHaveAttribute("placeholder", "Key saved");
    expect(card).not.toHaveTextContent("made-up");

    await waitFor(() => expect(card.querySelector("summary [data-status]")).toHaveTextContent("Off"));   // the key saved, still off
    await userEvent.click(screen.getByRole("switch"));
    expect(posts()).toContainEqual({ on: true });
    await waitFor(() => expect(screen.getByRole("switch")).toHaveAttribute("aria-checked", "true"));
    expect(screen.getByRole("switch")).toHaveAccessibleDescription("On. Which card? offers to find the store.");
    expect(card.querySelector("summary [data-status]")).toHaveTextContent("On");
    expect(refreshState).toHaveBeenCalled();   // Which card? learns of it from Runway's state
  });

  it("switched on with the private key missing, the row stays Not set", async () => {
    saved = { on: false, team_id: "A1B2C3D4E5", key_id: "F6G7H8I9J0", key_saved: false, ready: false };
    const card = await open();
    expect(card.querySelector("summary [data-status]")).toHaveTextContent("Not set");
    await userEvent.click(screen.getByRole("switch"));
    expect(posts()).toContainEqual({ on: true });
    await waitFor(() => expect(screen.getByRole("switch")).toHaveAttribute("aria-checked", "true"));
    expect(saved.ready).toBe(false);
    expect(card.querySelector("summary [data-status]")).toHaveTextContent("Not set");
    expect(screen.getByRole("switch")).toHaveAccessibleDescription("On, but a key is missing. Add it below.");
    expect(screen.getByLabelText("Private key")).toHaveAttribute("placeholder", "paste the .p8 file");
  });

  it("switched on with all three saved on a page served before the lookup was on, says to reload", async () => {
    app.lookupServed = false;
    saved = { on: true, team_id: "A1B2C3D4E5", key_id: "F6G7H8I9J0", key_saved: true, ready: true };
    await open();
    expect(screen.getByRole("switch")).toHaveAccessibleDescription("On. Reload Runway to start using it.");
  });

  it("says a key is missing before it says to reload, when both apply", async () => {
    app.lookupServed = false;
    saved = { on: true, team_id: "A1B2C3D4E5", key_id: null, key_saved: true, ready: false };
    await open();
    expect(screen.getByRole("switch")).toHaveAccessibleDescription("On, but a key is missing. Add it below.");
  });

  it("with a page served with the lookup on and all three saved, keeps the working line; the off line is unchanged", async () => {
    saved = { on: true, team_id: "A1B2C3D4E5", key_id: "F6G7H8I9J0", key_saved: true, ready: true };
    await open();
    expect(screen.getByRole("switch")).toHaveAccessibleDescription("On. Which card? offers to find the store.");
    await userEvent.click(screen.getByRole("switch"));
    await waitFor(() => expect(screen.getByRole("switch")).toHaveAccessibleDescription("Off. Which card? never asks for your location."));
  });

  it("keeps a Key ID being typed when the Team ID saves, and shows the Team ID as the server saved it", async () => {
    await open();
    const teamInput = screen.getByLabelText("Team ID");
    await userEvent.type(teamInput, " a1b2c3d4e5 ");
    await fireEvent.input(screen.getByLabelText("Key ID"), { target: { value: "F6G7" } });   // typed, not saved yet
    await userEvent.type(teamInput, "{Enter}");
    await waitFor(() => expect(posts()).toContainEqual({ team_id: " a1b2c3d4e5 " }));
    await waitFor(() => expect(teamInput).toHaveValue("A1B2C3D4E5"));
    expect(screen.getByLabelText("Key ID")).toHaveValue("F6G7");
    expect(posts()).not.toContainEqual(expect.objectContaining({ key_id: expect.anything() }));
  });

  it("leaves a Team ID changed while its save was in flight as typed", async () => {
    let release = () => {};
    const gate = new Promise<void>((r) => { release = r; });
    const answer = vi.mocked(api).getMockImplementation()!;
    vi.mocked(api).mockImplementation((async (path: string, o?: unknown) => {
      if (path === "/api/storelookup/settings") await gate;
      return answer(path, o as never);
    }) as never);
    await open();
    const teamInput = screen.getByLabelText("Team ID");
    await userEvent.type(teamInput, "a1b2{Enter}");
    await userEvent.type(teamInput, "c3");   // more typed while the first save is out
    release();
    await waitFor(() => expect(posts()).toContainEqual({ team_id: "a1b2" }));
    await waitFor(() => expect(refreshState).toHaveBeenCalled());
    expect(teamInput).toHaveValue("a1b2c3");
  });

  it("shows what's wrong with a key that isn't Apple's, keeping nothing", async () => {
    await open();
    await userEvent.type(screen.getByLabelText("Private key"), "not a key{Enter}");
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("That isn't a Maps private key."));
    expect(screen.getByLabelText("Private key")).toHaveAttribute("aria-invalid", "true");
    expect(saved.key_saved).toBe(false);
  });

  it("removes a saved key", async () => {
    saved = { on: true, team_id: "A1B2C3D4E5", key_id: "F6G7H8I9J0", key_saved: true, ready: true };
    const card = await open();
    expect(screen.getByLabelText("Team ID")).toHaveValue("A1B2C3D4E5");
    expect(card.querySelector("summary [data-status]")).toHaveTextContent("On");
    await userEvent.click(screen.getByRole("button", { name: "Remove key" }));
    expect(posts()).toContainEqual({ clear_key: true });
    await waitFor(() => expect(card.querySelector("summary [data-status]")).toHaveTextContent("Not set"));
    expect(screen.queryByRole("button", { name: "Remove key" })).toBeNull();
  });
});

// @vitest-environment jsdom
import { render, screen, waitFor, within } from "@testing-library/svelte";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("$lib/api", () => ({ api: vi.fn(), newPage: vi.fn() }));
vi.mock("svelte-sonner", () => ({ toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }) }));
vi.mock("$lib/categories.svelte", () => {
  const list = [{ name: "Travel", parent: null }, { name: "Hotels", parent: "Travel" }, { name: "Groceries", parent: null }, { name: "Trips", parent: null },
    { name: "Dining", parent: null }];
  return { loadCategories: vi.fn(async () => {}), categories: { list }, catLabel: (c: { name: string }) => c.name,
    categoryGroups: () => [{ label: "Spending", items: list }], catParentOf: (n: string) => list.find((c) => c.name === n)?.parent ?? null };
});

import { api } from "$lib/api";
import BestCard from "./BestCard.svelte";
import { calls } from "./fixtures";
import { forgetMapKit, MAPKIT_URL } from "./storeLookup";
import { pickCategory } from "../../../test/pick";

beforeEach(() => {
  vi.mocked(api).mockReset();
  vi.mocked(api).mockResolvedValue({ ok: true } as never);
});

describe("best card", () => {
  it("asks for portal rates when you'll book through the portal, and shows the portal note", async () => {
    const row = { id: 1, owner: "Alex", product: "Venture X", issuer: "capital_one", multiplier: 10, currency: "Capital One miles", cents: 1.4,
      return_pct: 14, value: null, bonus: null, needs_portal: true, portal_name: "Capital One Travel", portal_option: null,
      note: "Only when booked through Capital One Travel" };
    vi.mocked(api).mockImplementation((async (path: string) => ({ cards: [path.includes("portal=1") ? row : { ...row, multiplier: 2, needs_portal: false, note: null }] })) as never);
    render(BestCard, { person: "", version: 0, showOwner: false });
    await screen.findByText("Venture X");
    await pickCategory(screen.getByLabelText(/^Category of the purchase(:|$)/), "Hotels");
    expect(calls(/best\?/).at(-1)![0]).not.toContain("portal=1");
    await userEvent.click(screen.getByLabelText("I'll book through the issuer's travel portal"));
    expect(await screen.findByText("Only when booked through Capital One Travel")).toBeInTheDocument();
    expect(screen.getByText("Via Capital One Travel")).toBeInTheDocument();
    expect(calls(/best\?/).at(-1)![0]).toContain("portal=1");
  });

  it("only offers the portal for travel, and stops asking for portal rates when you pick something else", async () => {
    vi.mocked(api).mockResolvedValue({ cards: [] } as never);
    render(BestCard, { person: "", version: 0, showOwner: false });
    await screen.findByText("No open cards yet.");
    expect(screen.queryByLabelText("I'll book through the issuer's travel portal")).not.toBeInTheDocument();
    await pickCategory(screen.getByLabelText(/^Category of the purchase(:|$)/), "Travel");
    await userEvent.click(screen.getByLabelText("I'll book through the issuer's travel portal"));
    await waitFor(() => expect(calls(/best\?/).at(-1)![0]).toContain("portal=1"));
    await pickCategory(screen.getByLabelText(/^Category of the purchase(:|$)/), "Groceries");
    expect(screen.queryByLabelText("I'll book through the issuer's travel portal")).not.toBeInTheDocument();
    await waitFor(() => expect(calls(/best\?/).at(-1)![0]).toContain("category=Groceries"));
    expect(calls(/best\?/).at(-1)![0]).not.toContain("portal=1");
  });

  it("offers the portal for a category a card has a portal-only rate on, whatever it's called", async () => {
    const row = { id: 1, owner: "Alex", product: "Venture X", issuer: "capital_one", multiplier: 2, currency: "miles", cents: 1.4, return_pct: 2.8,
      value: null, bonus: null, needs_portal: false, portal_name: "Capital One Travel",
      portal_option: { multiplier: 10, return_pct: 14, portal_name: "Capital One Travel", value: null, note: "" }, note: null };
    vi.mocked(api).mockImplementation((async (path: string) => ({ cards: [path.includes("category=Trips") ? row : { ...row, portal_option: null }] })) as never);
    render(BestCard, { person: "", version: 0, showOwner: false });
    await screen.findByText("Venture X");
    await pickCategory(screen.getByLabelText(/^Category of the purchase(:|$)/), "Trips");
    expect(await screen.findByLabelText("I'll book through the issuer's travel portal")).toBeInTheDocument();
  });

  it("offers the better portal rate when portal isn't ticked", async () => {
    const row = { id: 1, owner: "Alex", product: "Venture X", issuer: "capital_one", multiplier: 2, currency: "miles", cents: 1.4, return_pct: 2.8,
      value: null, bonus: null, needs_portal: false, portal_name: "Capital One Travel",
      portal_option: { multiplier: 10, return_pct: 14, portal_name: "Capital One Travel", value: null, note: "" }, note: "10x if booked through Capital One Travel" };
    vi.mocked(api).mockResolvedValue({ cards: [row] } as never);
    render(BestCard, { person: "", version: 0, showOwner: false });
    expect(await screen.findByText("10x if booked through Capital One Travel")).toBeInTheDocument();
  });
});

describe("asking for the ranking", () => {
  const rank = (product: string, over = {}) => ({ id: 1, owner: "Alex", product, issuer: "chase", multiplier: 3, currency: "points", cents: 1.5, return_pct: 4.5, value: null,
    bonus: null, needs_portal: false, portal_name: null, portal_option: null, note: null, ...over });
  const deferred = <T,>() => { let resolve!: (v: T) => void, reject!: (e: Error) => void; const promise = new Promise<T>((a, b) => { resolve = a; reject = b; }); return { promise, resolve, reject }; };
  afterEach(() => { vi.useRealTimers(); });

  it("waits for a pause of 300ms in typing before asking again", async () => {
    vi.useFakeTimers();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    vi.mocked(api).mockResolvedValue({ cards: [rank("Freedom")] } as never);
    render(BestCard, { person: "", version: 0, showOwner: false });
    await vi.advanceTimersByTimeAsync(0);
    expect(calls(/best\?/)).toHaveLength(1);
    await user.type(screen.getByPlaceholderText("optional"), "250");
    await vi.advanceTimersByTimeAsync(299);
    expect(calls(/best\?/)).toHaveLength(1);
    await user.type(screen.getByPlaceholderText("optional"), "0");
    await vi.advanceTimersByTimeAsync(299);
    expect(calls(/best\?/)).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(1);
    expect(calls(/best\?/)).toHaveLength(2);
    expect(calls(/best\?/)[1][0]).toContain("amount=2500");
  });

  it("asks at once when the page's data was reloaded", async () => {
    vi.useFakeTimers();
    vi.mocked(api).mockResolvedValue({ cards: [rank("Freedom")] } as never);
    const { rerender } = render(BestCard, { person: "", version: 0, showOwner: false });
    await vi.advanceTimersByTimeAsync(0);
    await rerender({ person: "", version: 1, showOwner: false });
    await vi.advanceTimersByTimeAsync(0);
    expect(calls(/best\?/)).toHaveLength(2);
  });

  it("ignores an old answer that arrives after a newer one", async () => {
    vi.useFakeTimers();
    const first = deferred<{ cards: unknown[] }>(), second = deferred<{ cards: unknown[] }>();
    vi.mocked(api).mockReturnValueOnce(first.promise as never).mockReturnValueOnce(second.promise as never);
    render(BestCard, { person: "", version: 0, showOwner: false });
    await vi.advanceTimersByTimeAsync(0);
    screen.getByPlaceholderText("optional").focus();
    await userEvent.setup({ advanceTimers: vi.advanceTimersByTime }).type(screen.getByPlaceholderText("optional"), "9");
    await vi.advanceTimersByTimeAsync(300);
    expect(calls(/best\?/)).toHaveLength(2);
    second.resolve({ cards: [rank("Newer answer")] });
    await vi.advanceTimersByTimeAsync(0);
    expect(screen.getByText("Newer answer")).toBeInTheDocument();
    first.resolve({ cards: [rank("Older answer")] });
    await vi.advanceTimersByTimeAsync(0);
    expect(screen.queryByText("Older answer")).toBeNull();
    expect(screen.getByText("Newer answer")).toBeInTheDocument();
  });

  it("shows a skeleton while the first answer loads, and dims the list while a newer one does", async () => {
    vi.useFakeTimers();
    const first = deferred<{ cards: unknown[] }>(), second = deferred<{ cards: unknown[] }>();
    vi.mocked(api).mockReturnValueOnce(first.promise as never).mockReturnValueOnce(second.promise as never);
    const { rerender } = render(BestCard, { person: "", version: 0, showOwner: false });
    await vi.advanceTimersByTimeAsync(0);
    expect(screen.getByLabelText("Ranking your cards")).toHaveAttribute("aria-busy", "true");
    first.resolve({ cards: [rank("Freedom")] });
    await vi.advanceTimersByTimeAsync(0);
    expect(screen.queryByLabelText("Ranking your cards")).toBeNull();
    const list = screen.getByRole("list");
    expect(list).toHaveAttribute("aria-busy", "false");
    await rerender({ person: "", version: 1, showOwner: false });
    await vi.advanceTimersByTimeAsync(0);
    expect(list).toHaveAttribute("aria-busy", "true");
    expect(list.className).toContain("opacity-60");
    second.resolve({ cards: [rank("Freedom")] });
    await vi.advanceTimersByTimeAsync(0);
    expect(screen.getByRole("list")).toHaveAttribute("aria-busy", "false");
  });

  it("says in a friendly line that it couldn't rank, never the raw error, and Try again asks again", async () => {
    vi.mocked(api).mockRejectedValueOnce(new Error("HTTP 500: internal error at /api/churning/best"));
    render(BestCard, { person: "", version: 0, showOwner: false });
    expect(await screen.findByText(/Couldn’t rank your cards just now/)).toBeInTheDocument();
    expect(screen.queryByText(/HTTP 500/)).toBeNull();
    vi.mocked(api).mockResolvedValue({ cards: [rank("Freedom")] } as never);
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Freedom")).toBeInTheDocument();
    expect(screen.queryByText(/Couldn’t rank/)).toBeNull();
  });

  it("left to choose (the shell's drawer), names each card's owner once the cards ranked belong to more than one person", async () => {
    vi.mocked(api).mockResolvedValue({ cards: [rank("Sapphire Preferred", { id: 1, owner: "Alex" }), rank("Sapphire Preferred", { id: 2, owner: "Sam" })] } as never);
    const { unmount } = render(BestCard, { person: "", version: 0 });
    const rows = (await screen.findByRole("list")).querySelectorAll("li");
    expect(rows[0]).toHaveTextContent("· Alex");
    expect(rows[1]).toHaveTextContent("· Sam");
    unmount();

    vi.mocked(api).mockResolvedValue({ cards: [rank("Sapphire Preferred", { id: 1 }), rank("Freedom", { id: 2 })] } as never);
    render(BestCard, { person: "", version: 0 });
    const one = (await screen.findByRole("list")).querySelectorAll("li");
    expect(one[0]).toHaveTextContent("Sapphire Preferred");
    expect(screen.queryByText(/· Alex/)).toBeNull();
  });

  it("writes the money in a row one way, to the cent", async () => {
    vi.mocked(api).mockResolvedValue({ cards: [rank("Freedom", { value: 1.5, bonus: { remaining: 1250.5, deadline: "2026-12-01", amount: 200, currency: "cash" } })] } as never);
    render(BestCard, { person: "", version: 0, showOwner: false, today: "2026-09-30" });
    const row = (await screen.findByRole("list")).querySelector("li")!;
    expect(row).toHaveTextContent("bonus: $1,250.50 to go");
    expect(row).toHaveTextContent("$1.50");
  });
});

describe("the answer", () => {
  const rank = (product: string, over = {}) => ({ id: 1, owner: "Alex", product, issuer: "chase", multiplier: 4, currency: "Amex Membership Rewards", cents: 1.5, return_pct: 6,
    value: null, bonus: null, needs_portal: false, portal_name: null, portal_option: null, note: null, ...over });

  it("opens on Anything (base rates), asked for everyone's cards, with no store or place to choose", async () => {
    vi.mocked(api).mockResolvedValue({ cards: [rank("Gold")] } as never);
    render(BestCard, { person: "", version: 0 });
    await screen.findByText("Gold");
    expect(screen.getByLabelText(/^Category of the purchase(:|$)/)).toHaveTextContent("Anything (base rates)");
    expect(calls(/best\?/)).toHaveLength(1);
    expect(calls(/best\?/)[0][0]).toBe("/api/churning/best?category=&owner=&amount=");
    expect(screen.queryByText(/Wrong store/)).toBeNull();
    expect(screen.queryByText(/store|last used/i)).toBeNull();
  });

  it("puts the best card first on its own panel, says how it earns, and lists the rest under Next best", async () => {
    vi.mocked(api).mockResolvedValue({ cards: [rank("Gold", { value: 15 }), rank("Sapphire", { id: 2, multiplier: 1, return_pct: 1.5, value: 3.75 }), rank("Freedom", { id: 3, multiplier: 1, return_pct: 1 })] } as never);
    render(BestCard, { person: "", version: 0, showOwner: false });
    await screen.findByText("Gold");
    const rows = screen.getByRole("list").querySelectorAll("li");
    expect(rows).toHaveLength(3);
    expect(rows[0]).toHaveAttribute("data-best");
    expect(rows[0]).toHaveTextContent("Use");
    expect(rows[0]).toHaveTextContent("4x Amex Membership Rewards at 1.5¢");
    expect(rows[0]).toHaveTextContent("6.0%");
    expect(rows[0]).toHaveTextContent("$15.00");
    expect(rows[1]).toHaveTextContent("Next best");
    expect(rows[1]).toHaveTextContent("Sapphire");
    expect(rows[1]).toHaveTextContent("1.5%");
    expect(rows[2]).not.toHaveTextContent("Next best");
    expect(rows[2]).toHaveTextContent("Freedom");
    expect(rows[1]).not.toHaveAttribute("data-best");
  });

  it("shows a sign-up bonus to hit in amber, with its date read against the day it was given", async () => {
    vi.mocked(api).mockResolvedValue({ cards: [rank("Gold", { bonus: { remaining: 1180, deadline: "2027-01-05", amount: 60000, currency: "mr" } })] } as never);
    render(BestCard, { person: "", version: 0, showOwner: false, today: "2026-12-30" });
    const note = await screen.findByText(/to hit its bonus/);
    expect(note).toHaveClass("bg-warning/10");
    expect(note).toHaveTextContent("$1,180.00 to go by Jan 5, 2027");
  });
});

// The store lookup (#751), with the browser's location and Apple's MapKit JS faked: a made-up spot in the sea a little
// off Null Island (0°, 0°, where no store is), and made-up places around it. Nothing here reaches Apple or a real place.
describe("the store lookup", () => {
  const AT = { latitude: 0.0123, longitude: 0.0456 };
  const north = (m: number) => ({ latitude: AT.latitude + m / 111195, longitude: AT.longitude });   // m metres north of AT
  const place = (name: string, kind: string | null, m: number) => ({ name, pointOfInterestCategory: kind, coordinate: north(m) });
  const AROUND = { places: [place("Corner Cafe", "Cafe", 60), place("Fresh Fields Market", "FoodMarket", 10), place("Main St Fuel", "GasStation", 90)] };
  const rank = (product: string) => ({ id: 1, owner: "Alex", product, issuer: "chase", multiplier: 3, currency: "points", cents: 1.5, return_pct: 4.5,
    value: null, bonus: null, needs_portal: false, portal_name: null, portal_option: null, note: null });
  const CARD: Record<string, string> = { Groceries: "Grocery Card", Dining: "Dining Card", Hotels: "Hotel Card", Travel: "Travel Card" };
  const SCRIPT = `script[src="${MAPKIT_URL}"]`;
  const READY_HOOK = "__runwayMapKitReady";

  type Reply = unknown;
  let fake: {
    status: EventTarget & { state: PermissionState }; locate: ReturnType<typeof vi.fn>; query: ReturnType<typeof vi.fn>;
    searches: { center: { latitude: number; longitude: number }; radius: number }[]; tokens: string[]; release: () => void; reply: Reply;
    expired: boolean; authorize: (done: (t: string) => void) => void;
  };
  let observer: MutationObserver;

  /** The browser and Apple, as each test needs them. `permission`: the location's permission as the page opens.
   *  `error`: the location's error code (1: refused). `hold`: the location waits for fake.release(). `silent`: allowing it
   *  at the prompt leaves the permission at "prompt" with no event (as Safari may). `script`: Apple's script loads, fails
   *  to load, or never answers. `reply`: what the search answers ("never": nothing; an Error: fails). */
  function install({ permission = "granted" as PermissionState, accuracy = 10, error = 0, hold = false, silent = false,
    script = "load" as "load" | "fail" | "stall", reply = AROUND as Reply } = {}) {
    observer?.disconnect();
    const status = Object.assign(new EventTarget(), { state: permission });
    const query = vi.fn(async () => status);
    fake = { status, query, searches: [], tokens: [], release: () => {}, locate: vi.fn(), reply, expired: false, authorize: () => {} };
    fake.locate.mockImplementation((ok: PositionCallback, fail: PositionErrorCallback) => {
      const answer = () => {
        if (error) { fail({ code: error } as GeolocationPositionError); return; }
        if (status.state === "prompt" && !silent) { status.state = "granted"; status.dispatchEvent(new Event("change")); }   // allowed at the prompt
        ok({ coords: { ...AT, accuracy } } as GeolocationPosition);
      };
      if (hold) fake.release = answer; else queueMicrotask(answer);
    });
    Object.defineProperty(navigator, "permissions", { configurable: true, value: { query } });
    Object.defineProperty(navigator, "geolocation", { configurable: true, value: { getCurrentPosition: fake.locate, watchPosition: vi.fn() } });
    const mapkit = {
      init: vi.fn((o: { authorizationCallback: (done: (t: string) => void) => void }) => {
        fake.authorize = o.authorizationCallback;
        o.authorizationCallback((t) => fake.tokens.push(t));
      }),
      Coordinate: class { constructor(readonly latitude: number, readonly longitude: number) {} },
      PointsOfInterestSearch: class {
        constructor(o: { center: { latitude: number; longitude: number }; radius: number }) { fake.searches.push(o); }
        search(done: (error: unknown, result?: unknown) => void) {
          const answer = () => {
            if (fake.reply === "never") return;
            if (fake.reply instanceof Error) done(fake.reply); else done(null, fake.reply);
          };
          if (!fake.expired) { answer(); return; }
          fake.expired = false;   // the token ran out: MapKit JS asks for a fresh one, and searches once it has it
          fake.authorize((t) => { fake.tokens.push(t); answer(); });
        }
      },
    };
    observer = new MutationObserver((records) => {
      for (const r of records) for (const n of r.addedNodes) {
        if (!(n instanceof HTMLScriptElement) || n.src !== MAPKIT_URL) continue;
        if (script === "stall") continue;   // no callback and no error, as when the connection hangs
        if (script === "fail") { n.dispatchEvent(new Event("error")); continue; }
        const w = window as unknown as Record<string, unknown>;
        w.mapkit = mapkit;
        (w[n.dataset.callback!] as () => void)();
      }
    });
    observer.observe(document.head, { childList: true });
  }

  beforeEach(() => {
    vi.mocked(api).mockImplementation((async (path: string) => {
      if (path === "/api/churning/maptoken") return { token: "made-up-token", expires_in: 300 };
      const category = new URLSearchParams(path.split("?")[1]).get("category") ?? "";
      return { cards: [rank(CARD[category] ?? "Everyday Card")] };
    }) as never);
  });
  afterEach(() => {
    observer?.disconnect();
    document.querySelectorAll(SCRIPT).forEach((s) => s.remove());
    forgetMapKit();
    for (const k of ["permissions", "geolocation"]) delete (navigator as unknown as Record<string, unknown>)[k];
    delete (window as unknown as { webkit?: unknown }).webkit;
    vi.useRealTimers();
    vi.restoreAllMocks();
  });
  const picker = () => screen.queryByLabelText(/^Category of the purchase(:|$)/);
  const lastAsked = () => new URLSearchParams(calls(/best\?/).at(-1)![0].split("?")[1]);

  it("off (the default), is today's view: no location asked, no token, no Apple script", async () => {
    install();
    render(BestCard, { person: "", version: 0 });
    expect(await screen.findByText("Everyday Card")).toBeInTheDocument();
    await new Promise((r) => setTimeout(r, 20));
    expect(fake.query).not.toHaveBeenCalled();
    expect(fake.locate).not.toHaveBeenCalled();
    expect(calls(/maptoken/)).toHaveLength(0);
    expect(document.querySelector(SCRIPT)).toBeNull();
    expect(screen.queryByText(/store|location|close by/i)).toBeNull();
    expect(picker()).toBeInTheDocument();
  });

  it("the first time, offers to find the store, and the browser asks for the location only after Use my location", async () => {
    install({ permission: "prompt" });
    render(BestCard, { person: "", version: 0, lookup: true });
    expect(await screen.findByText("Find the store I’m in")).toBeInTheDocument();
    expect(screen.getByText("Uses your location once each time you open this. It isn’t saved.")).toBeInTheDocument();
    expect(picker()).toBeInTheDocument();   // today's picker under it, working as it does today
    expect(await screen.findByText("Everyday Card")).toBeInTheDocument();
    await new Promise((r) => setTimeout(r, 20));
    expect(fake.locate).not.toHaveBeenCalled();
    expect(calls(/maptoken/)).toHaveLength(0);
    expect(document.querySelector(SCRIPT)).toBeNull();

    await userEvent.click(screen.getByRole("button", { name: "Use my location" }));
    expect(fake.locate).toHaveBeenCalledTimes(1);
    expect(fake.locate.mock.calls[0][2]).toEqual({ enableHighAccuracy: true, timeout: 30_000, maximumAge: 0 });   // the prompt may count in it
    expect(await screen.findByText("Fresh Fields Market · Groceries")).toBeInTheDocument();
    expect(screen.queryByText("Find the store I’m in")).toBeNull();
    expect(navigator.geolocation.watchPosition).not.toHaveBeenCalled();
  });

  it("allowed already, looks on opening with the picker usable meanwhile, then names the store clearly nearest and ranks for it", async () => {
    install({ hold: true });
    render(BestCard, { person: "", version: 0, lookup: true });
    const looking = await screen.findByText("Finding where you are…");
    expect(looking.closest("[role=status]")).toHaveClass("lookup-pulse");
    expect(picker()).toBeInTheDocument();
    expect(await screen.findByText("Everyday Card")).toBeInTheDocument();   // base rates while it looks
    expect(fake.locate).toHaveBeenCalledTimes(1);

    fake.release();
    expect(await screen.findByText("Fresh Fields Market · Groceries")).toBeInTheDocument();
    expect(await screen.findByText("Grocery Card")).toBeInTheDocument();
    expect(lastAsked().get("category")).toBe("Groceries");
    // the store replaces the picker; the amount stays
    expect(picker()).toBeNull();
    expect(screen.getByPlaceholderText("optional")).toBeInTheDocument();
    expect(screen.getByText("Wrong store?")).toBeInTheDocument();
    const others = within(screen.getByRole("list", { name: "Wrong store?" })).getAllByRole("button").map((b) => b.textContent!.trim());
    expect(others).toEqual(["Corner Cafe · Dining", "Main St Fuel · Anything", "Pick a category instead"]);
    // one search, 150 m around the location, by Apple's script with only its services library
    expect(fake.searches).toHaveLength(1);
    expect(fake.searches[0].radius).toBe(150);
    expect(fake.searches[0].center).toMatchObject(AT);
    const scripts = document.querySelectorAll<HTMLScriptElement>(SCRIPT);
    expect(scripts).toHaveLength(1);
    expect(scripts[0].dataset.libraries).toBe("services");
    expect(fake.tokens).toEqual(["made-up-token"]);
    expect(calls(/maptoken/)).toHaveLength(1);
    expect(fake.locate).toHaveBeenCalledTimes(1);
    expect(fake.locate.mock.calls[0][2]).toEqual({ enableHighAccuracy: true, timeout: 5000, maximumAge: 0 });
  });

  it("Wrong store? re-ranks for the store tapped, and Pick a category instead goes back to the picker at base rates", async () => {
    install();
    render(BestCard, { person: "", version: 0, lookup: true });
    await screen.findByText("Fresh Fields Market · Groceries");
    await userEvent.click(screen.getByRole("button", { name: "Corner Cafe · Dining" }));
    expect(await screen.findByText("Corner Cafe · Dining", { selector: "[role=status] span" })).toBeInTheDocument();
    expect(await screen.findByText("Dining Card")).toBeInTheDocument();
    expect(lastAsked().get("category")).toBe("Dining");
    expect(screen.getByRole("button", { name: "Fresh Fields Market · Groceries" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Corner Cafe · Dining" })).toBeNull();

    await userEvent.click(screen.getByRole("button", { name: "Main St Fuel · Anything" }));
    expect(await screen.findByText("Everyday Card")).toBeInTheDocument();
    expect(lastAsked().get("category")).toBe("");

    await userEvent.click(screen.getByRole("button", { name: "Pick a category instead" }));
    expect(picker()).toHaveTextContent("Anything (base rates)");
    expect(screen.queryByText("Wrong store?")).toBeNull();
    expect(screen.queryByText(/Main St Fuel/)).toBeNull();
    expect(screen.queryByText("No store found nearby.")).toBeNull();
    await pickCategory(picker()!, "Groceries");
    expect(await screen.findByText("Grocery Card")).toBeInTheDocument();
    expect(fake.locate).toHaveBeenCalledTimes(1);   // picking by hand never looks again
  });

  it("keeps the amount and the travel portal working with a store picked", async () => {
    install({ reply: { places: [place("Harbor View Inn", "Hotel", 5)] } });
    render(BestCard, { person: "", version: 0, lookup: true });
    await screen.findByText("Harbor View Inn · Hotels");
    await userEvent.type(screen.getByPlaceholderText("optional"), "180");
    await waitFor(() => expect(lastAsked().get("amount")).toBe("180"));
    expect(lastAsked().get("category")).toBe("Hotels");
    await userEvent.click(screen.getByLabelText("I'll book through the issuer's travel portal"));
    await waitFor(() => expect(lastAsked().get("portal")).toBe("1"));
    expect(lastAsked().get("category")).toBe("Hotels");
  });

  it("with a few places close by, asks Where are you? at base rates, and a place picked is ranked for", async () => {
    install({ reply: { places: [place("Fresh Fields Market", "FoodMarket", 10), place("Corner Cafe", "Cafe", 15)] } });
    render(BestCard, { person: "", version: 0, lookup: true });
    expect(await screen.findByText("A few places are close by")).toBeInTheDocument();
    const list = screen.getByRole("list", { name: "Where are you?" });
    expect(within(list).getAllByRole("button").map((b) => b.textContent!.trim()))
      .toEqual(["Fresh Fields Market · Groceries", "Corner Cafe · Dining", "Pick a category instead"]);
    expect(picker()).toHaveTextContent("Anything (base rates)");
    expect(await screen.findByText("Everyday Card")).toBeInTheDocument();
    expect(lastAsked().get("category")).toBe("");

    await userEvent.click(within(list).getByRole("button", { name: "Corner Cafe · Dining" }));
    expect(await screen.findByText("Dining Card")).toBeInTheDocument();
    expect(screen.getByText("Wrong store?")).toBeInTheDocument();
  });

  it("doesn't guess with a rough location, however far apart the places are", async () => {
    install({ accuracy: 80 });
    render(BestCard, { person: "", version: 0, lookup: true });
    expect(await screen.findByText("A few places are close by")).toBeInTheDocument();
  });

  it("with nothing found, shows the picker with No store found nearby. and Try again, which looks again", async () => {
    install({ reply: { places: [] } });
    render(BestCard, { person: "", version: 0, lookup: true });
    expect(await screen.findByText("No store found nearby.")).toBeInTheDocument();
    expect(picker()).toHaveTextContent("Anything (base rates)");
    expect(await screen.findByText("Everyday Card")).toBeInTheDocument();
    fake.reply = AROUND;
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Fresh Fields Market · Groceries")).toBeInTheDocument();
    expect(screen.queryByText("No store found nearby.")).toBeNull();
    expect(fake.locate).toHaveBeenCalledTimes(2);
    expect(fake.searches).toHaveLength(2);
    expect(document.querySelectorAll(SCRIPT)).toHaveLength(1);   // Apple's script, once
  });

  it("with the location blocked, shows today's picker and adds nothing, never loading Apple's script", async () => {
    install({ permission: "denied" });
    const { unmount } = render(BestCard, { person: "", version: 0, lookup: true });
    expect(await screen.findByText("Everyday Card")).toBeInTheDocument();
    await new Promise((r) => setTimeout(r, 20));
    expect(fake.locate).not.toHaveBeenCalled();
    expect(screen.queryByText(/Find the store|No store found|Finding where|Couldn’t get/)).toBeNull();
    unmount();

    install({ permission: "prompt", error: 1 });   // refused at the browser's prompt
    render(BestCard, { person: "", version: 0, lookup: true });
    await userEvent.click(await screen.findByRole("button", { name: "Use my location" }));
    await waitFor(() => expect(screen.queryByText("Finding where you are…")).toBeNull());
    expect(screen.queryByText(/Find the store|No store found|Couldn’t get/)).toBeNull();
    expect(picker()).toBeInTheDocument();
    expect(document.querySelector(SCRIPT)).toBeNull();
    expect(calls(/maptoken/)).toHaveLength(0);
  });

  it("when Apple's script won't load, or the search fails or answers nonsense, says No store found nearby. and nothing else", async () => {
    const error = vi.spyOn(console, "error");
    for (const how of [{ script: "fail" as const }, { reply: new Error("search failed") }, { reply: null }, { reply: {} },
      { reply: { places: "nearby" } }, { reply: { places: [{ name: "No coordinate" }, { coordinate: north(5) }, null] } }]) {
      install(how);
      const { unmount } = render(BestCard, { person: "", version: 0, lookup: true });
      expect(await screen.findByText("No store found nearby.")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
      expect(picker()).toBeInTheDocument();
      expect(screen.queryByText(/search failed|nearby"|undefined|null/)).toBeNull();
      unmount();
      observer.disconnect();
      document.querySelectorAll(SCRIPT).forEach((s) => s.remove());
      forgetMapKit();
    }
    expect(error).not.toHaveBeenCalled();
  });

  it("when no token comes (the lookup switched off meanwhile), says No store found nearby. and loads no script", async () => {
    install();
    vi.mocked(api).mockImplementation((async (path: string) => {
      if (path === "/api/churning/maptoken") throw Object.assign(new Error("Store lookup isn't on."), { status: 404 });
      return { cards: [rank("Everyday Card")] };
    }) as never);
    render(BestCard, { person: "", version: 0, lookup: true });
    expect(await screen.findByText("No store found nearby.")).toBeInTheDocument();
    expect(screen.queryByText("Store lookup isn't on.")).toBeNull();
    expect(document.querySelector(SCRIPT)).toBeNull();
  });

  it("when this hour's lookups are used up (a 429), says so without Try again and loads no script", async () => {
    install();
    vi.mocked(api).mockImplementation((async (path: string) => {
      if (path === "/api/churning/maptoken") throw Object.assign(new Error("Too many store lookups this hour."), { status: 429 });
      return { cards: [rank("Everyday Card")] };
    }) as never);
    render(BestCard, { person: "", version: 0, lookup: true });
    expect(await screen.findByText("Too many lookups this hour. Try again later.")).toBeInTheDocument();
    expect(screen.queryByText("No store found nearby.")).toBeNull();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
    expect(screen.getByLabelText("Category of the purchase")).toBeInTheDocument();   // today's picker, still usable
    expect(document.querySelector(SCRIPT)).toBeNull();
  });

  it("when a token MapKit JS asks for after loading gets a 429, says Too many lookups this hour without Try again", async () => {
    vi.useFakeTimers();
    install({ reply: { places: [] } });
    render(BestCard, { person: "", version: 0, lookup: true });
    await vi.advanceTimersByTimeAsync(0);
    await vi.advanceTimersByTimeAsync(0);
    expect(screen.getByText("No store found nearby.")).toBeInTheDocument();
    expect(fake.tokens).toEqual(["made-up-token"]);
    vi.mocked(api).mockImplementation((async (path: string) => {   // this hour's lookups used up since
      if (path === "/api/churning/maptoken") throw Object.assign(new Error("Too many store lookups this hour."), { status: 429 });
      return { cards: [rank("Everyday Card")] };
    }) as never);
    fake.expired = true;
    fake.reply = AROUND;
    screen.getByRole("button", { name: "Try again" }).click();
    await vi.advanceTimersByTimeAsync(0);
    await vi.advanceTimersByTimeAsync(0);
    expect(calls(/maptoken/)).toHaveLength(2);
    expect(screen.getByText("Too many lookups this hour. Try again later.")).toBeInTheDocument();   // at once, not after the 6 seconds
    expect(screen.queryByText("No store found nearby.")).toBeNull();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
    expect(fake.tokens).toEqual(["made-up-token"]);
    expect(document.querySelectorAll(SCRIPT)).toHaveLength(1);
    expect(screen.getByLabelText("Category of the purchase")).toBeInTheDocument();
  });

  it("gives up 6 seconds after it starts when the search never answers", async () => {
    vi.useFakeTimers();
    install({ reply: "never" });
    render(BestCard, { person: "", version: 0, lookup: true });
    await vi.advanceTimersByTimeAsync(0);
    await vi.advanceTimersByTimeAsync(0);
    expect(screen.getByText("Finding where you are…")).toBeInTheDocument();
    expect(fake.searches).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(5999);
    expect(screen.getByText("Finding where you are…")).toBeInTheDocument();
    await vi.advanceTimersByTimeAsync(1);
    expect(screen.getByText("No store found nearby.")).toBeInTheDocument();
    expect(screen.queryByText("Finding where you are…")).toBeNull();
  });

  it("when Apple's script stalls (no callback, no error), gives up, takes the script out, and the next Try again loads it afresh", async () => {
    vi.useFakeTimers();
    install({ script: "stall" });
    render(BestCard, { person: "", version: 0, lookup: true });
    await vi.advanceTimersByTimeAsync(0);
    await vi.advanceTimersByTimeAsync(0);
    expect(document.querySelectorAll(SCRIPT)).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(6000);
    expect(screen.getByText("No store found nearby.")).toBeInTheDocument();
    expect(document.querySelector(SCRIPT)).toBeNull();
    expect(Object.keys(window).filter((k) => k.startsWith(READY_HOOK))).toEqual([]);
    install();   // Apple answers this time
    screen.getByRole("button", { name: "Try again" }).click();
    await vi.advanceTimersByTimeAsync(0);
    await vi.advanceTimersByTimeAsync(0);
    expect(screen.getByText("Fresh Fields Market · Groceries")).toBeInTheDocument();
    expect(fake.searches).toHaveLength(1);
  });

  it("when the token's request never answers, gives up, and the next Try again makes a new token request and works", async () => {
    vi.useFakeTimers();
    install();
    const stuck: ((r: { token: string }) => void)[] = [];
    vi.mocked(api).mockImplementation((async (path: string) => {
      if (path === "/api/churning/maptoken") {
        if (stuck.length === 0) return new Promise((resolve) => stuck.push(resolve as (r: { token: string }) => void));   // the first request hangs
        return { token: "made-up-token", expires_in: 300 };
      }
      const category = new URLSearchParams(path.split("?")[1]).get("category") ?? "";
      return { cards: [rank(CARD[category] ?? "Everyday Card")] };
    }) as never);
    render(BestCard, { person: "", version: 0, lookup: true });
    await vi.advanceTimersByTimeAsync(0);
    await vi.advanceTimersByTimeAsync(6000);
    expect(screen.getByText("No store found nearby.")).toBeInTheDocument();
    expect(calls(/maptoken/)).toHaveLength(1);
    expect(document.querySelector(SCRIPT)).toBeNull();
    screen.getByRole("button", { name: "Try again" }).click();
    await vi.advanceTimersByTimeAsync(0);
    await vi.advanceTimersByTimeAsync(0);
    expect(calls(/maptoken/)).toHaveLength(2);
    expect(screen.getByText("Fresh Fields Market · Groceries")).toBeInTheDocument();
    stuck[0]({ token: "late-token" });   // the abandoned request answers at last: nothing changes
    await vi.advanceTimersByTimeAsync(0);
    await vi.advanceTimersByTimeAsync(0);
    expect(document.querySelectorAll(SCRIPT)).toHaveLength(1);
    expect(fake.searches).toHaveLength(1);
    expect(fake.tokens).toEqual(["made-up-token"]);
    expect(screen.getByText("Fresh Fields Market · Groceries")).toBeInTheDocument();
  });

  // Taps Use my location with fake timers on, once Which card? offers it.
  const tapUseMyLocation = async () => {
    render(BestCard, { person: "", version: 0, lookup: true });
    await vi.advanceTimersByTimeAsync(0);
    screen.getByRole("button", { name: "Use my location" }).click();
    await vi.advanceTimersByTimeAsync(0);
    expect(screen.getByText("Finding where you are…")).toBeInTheDocument();
  };
  const settle = async () => { await vi.advanceTimersByTimeAsync(0); await vi.advanceTimersByTimeAsync(0); };
  const expectNoLocation = () => {
    expect(screen.queryByText("Finding where you are…")).toBeNull();
    expect(screen.getByText("Couldn’t get your location.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
    expect(screen.queryByText("No store found nearby.")).toBeNull();
    expect(picker()).toBeInTheDocument();
  };

  it("gives up 30 seconds after the tap when the location is neither allowed nor refused, and Try again asks again", async () => {
    vi.useFakeTimers();
    install({ permission: "prompt", hold: true });   // never released: a prompt nobody answers, or that never came up
    await tapUseMyLocation();
    await vi.advanceTimersByTimeAsync(29_999);
    expect(screen.getByText("Finding where you are…")).toBeInTheDocument();
    await vi.advanceTimersByTimeAsync(1);
    expectNoLocation();
    expect(document.querySelector(SCRIPT)).toBeNull();
    expect(calls(/maptoken/)).toHaveLength(0);
    screen.getByRole("button", { name: "Try again" }).click();
    await vi.advanceTimersByTimeAsync(0);
    expect(fake.locate).toHaveBeenCalledTimes(2);
    fake.release();
    await settle();
    expect(screen.getByText("Fresh Fields Market · Groceries")).toBeInTheDocument();
    expect(screen.queryByText("Couldn’t get your location.")).toBeNull();
  });

  it("holds that limit, and still finds the store, in a browser that never says the location was allowed", async () => {
    vi.useFakeTimers();
    install({ permission: "prompt", hold: true, silent: true });
    await tapUseMyLocation();
    await vi.advanceTimersByTimeAsync(10_000);
    fake.release();
    await settle();
    expect(screen.getByText("Fresh Fields Market · Groceries")).toBeInTheDocument();
  });

  it("gives up 6 seconds after the location is allowed when it never comes", async () => {
    vi.useFakeTimers();
    install({ permission: "prompt", hold: true });
    await tapUseMyLocation();
    await vi.advanceTimersByTimeAsync(10_000);
    fake.status.state = "granted";
    fake.status.dispatchEvent(new Event("change"));
    await vi.advanceTimersByTimeAsync(5999);
    expect(screen.getByText("Finding where you are…")).toBeInTheDocument();
    await vi.advanceTimersByTimeAsync(1);
    expectNoLocation();
  });

  it("allowed already, says Couldn’t get your location. when the browser can't find it, or never answers", async () => {
    for (const error of [2, 3]) {   // POSITION_UNAVAILABLE, TIMEOUT
      install({ error });
      const { unmount } = render(BestCard, { person: "", version: 0, lookup: true });
      expect(await screen.findByText("Couldn’t get your location.")).toBeInTheDocument();
      expectNoLocation();
      expect(fake.searches).toHaveLength(0);
      unmount();
    }
    vi.useFakeTimers();
    install({ hold: true });
    render(BestCard, { person: "", version: 0, lookup: true });
    await vi.advanceTimersByTimeAsync(5999);
    expect(screen.getByText("Finding where you are…")).toBeInTheDocument();
    await vi.advanceTimersByTimeAsync(1);
    expectNoLocation();
  });

  it("doesn't count the time the browser's prompt is up against those 6 seconds", async () => {
    vi.useFakeTimers();
    install({ permission: "prompt", hold: true });
    render(BestCard, { person: "", version: 0, lookup: true });
    await vi.advanceTimersByTimeAsync(0);
    screen.getByRole("button", { name: "Use my location" }).click();
    await vi.advanceTimersByTimeAsync(10_000);   // deciding whether to allow it
    expect(screen.getByText("Finding where you are…")).toBeInTheDocument();
    fake.release();
    await vi.advanceTimersByTimeAsync(0);
    await vi.advanceTimersByTimeAsync(0);
    expect(screen.getByText("Fresh Fields Market · Groceries")).toBeInTheDocument();
  });

  it("never lets a slow lookup replace a category picked by hand meanwhile", async () => {
    install({ hold: true });
    render(BestCard, { person: "", version: 0, lookup: true });
    await screen.findByText("Finding where you are…");
    await pickCategory(picker()!, "Travel");
    expect(screen.queryByText("Finding where you are…")).toBeNull();
    expect(await screen.findByText("Travel Card")).toBeInTheDocument();
    fake.release();
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByText(/Fresh Fields Market/)).toBeNull();
    expect(screen.getByText("Travel Card")).toBeInTheDocument();
    expect(lastAsked().get("category")).toBe("Travel");
  });

  it("sends Runway's server neither the location nor the places, and keeps nothing in the browser's storage", async () => {
    const set = vi.spyOn(Storage.prototype, "setItem");
    const cookie = document.cookie;
    install();
    render(BestCard, { person: "", version: 0, lookup: true });
    await screen.findByText("Fresh Fields Market · Groceries");
    await userEvent.click(screen.getByRole("button", { name: "Corner Cafe · Dining" }));
    await screen.findByText("Dining Card");
    const sent = JSON.stringify(vi.mocked(api).mock.calls);
    for (const said of ["Fresh Fields", "Corner Cafe", "Main St Fuel", "FoodMarket", "Cafe\"", String(AT.latitude), String(AT.longitude), "0.012", "0.045"])
      expect(sent).not.toContain(said);
    expect(calls(/maptoken/)).toEqual([["/api/churning/maptoken", { keep: true }]]);
    expect(set).not.toHaveBeenCalled();
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
    expect(document.cookie).toBe(cookie);
  });

  // In the iPhone app the location comes over its native bridge (locationBridge.ts), never from WebKit's own.
  describe("in the iPhone app", () => {
    const HERE = { ...AT, accuracy: 10 };
    const never = () => new Promise<unknown>(() => { /* iOS's prompt is up, or the app never answers */ });
    /** The app's bridges: `status` and `locate` answer runwayLocation's two messages; `location: false` is a build without it. */
    function installApp({ status = async () => ({ state: "granted" }) as unknown, locate = async () => HERE as unknown, location = true } = {}) {
      const post = vi.fn((m: { op: string }) => (m.op === "status" ? status() : locate()));
      (window as unknown as { webkit: unknown }).webkit = { messageHandlers: { runwayStores: { postMessage: vi.fn(never) },
        ...(location ? { runwayLocation: { postMessage: post } } : {}) } };
      return { post, located: () => post.mock.calls.filter(([m]) => m.op === "locate").length };
    }
    const expectWebKitUnasked = () => { expect(fake.locate).not.toHaveBeenCalled(); expect(fake.query).not.toHaveBeenCalled(); };

    it("allowed already, looks on opening with the app's location", async () => {
      install();
      const app = installApp();
      render(BestCard, { person: "", version: 0, lookup: true });
      expect(await screen.findByText("Fresh Fields Market · Groceries")).toBeInTheDocument();
      expect(app.post.mock.calls).toEqual([[{ op: "status" }], [{ op: "locate" }]]);
      expect(fake.searches[0].center).toMatchObject(AT);
      expectWebKitUnasked();
    });

    it("not asked yet, offers to find the store and asks only on a tap", async () => {
      install();
      const app = installApp({ status: async () => ({ state: "prompt" }) });
      render(BestCard, { person: "", version: 0, lookup: true });
      const use = await screen.findByRole("button", { name: "Use my location" });
      await new Promise((r) => setTimeout(r, 20));
      expect(app.located()).toBe(0);
      expect(document.querySelector(SCRIPT)).toBeNull();
      await userEvent.click(use);
      expect(await screen.findByText("Fresh Fields Market · Groceries")).toBeInTheDocument();
      expect(app.located()).toBe(1);
      expectWebKitUnasked();
    });

    it("refused, now or before, shows today's picker and adds nothing", async () => {
      install();
      const before = installApp({ status: async () => ({ state: "denied" }) });
      const { unmount } = render(BestCard, { person: "", version: 0, lookup: true });
      expect(await screen.findByText("Everyday Card")).toBeInTheDocument();
      await new Promise((r) => setTimeout(r, 20));
      expect(before.located()).toBe(0);
      expect(screen.queryByText(/Find the store|No store found|Finding where|Couldn’t get/)).toBeNull();
      unmount();

      installApp({ status: async () => ({ state: "prompt" }), locate: async () => ({ error: "denied" }) });
      render(BestCard, { person: "", version: 0, lookup: true });
      await userEvent.click(await screen.findByRole("button", { name: "Use my location" }));
      await waitFor(() => expect(screen.queryByText("Finding where you are…")).toBeNull());
      expect(screen.queryByText(/Find the store|No store found|Couldn’t get/)).toBeNull();
      expect(picker()).toBeInTheDocument();
      expect(document.querySelector(SCRIPT)).toBeNull();
      expectWebKitUnasked();
    });

    it("says Couldn’t get your location. when the app has none, refuses or answers nonsense, and Try again asks it again", async () => {
      install();
      const refuse = async () => { throw new Error("Not available here."); };
      for (const how of [{ locate: async () => ({ error: "unavailable" }) }, { locate: refuse }, { locate: async () => null }, { locate: async () => ({ ...HERE, latitude: "0" }) },
        { status: refuse }, { status: async () => ({ state: "always" }) }]) {
        installApp(how);
        const { unmount } = render(BestCard, { person: "", version: 0, lookup: true });
        expect(await screen.findByText("Couldn’t get your location.")).toBeInTheDocument();
        expectNoLocation();
        expect(screen.queryByText(/Not available here/)).toBeNull();
        installApp();
        await userEvent.click(screen.getByRole("button", { name: "Try again" }));
        expect(await screen.findByText("Fresh Fields Market · Groceries")).toBeInTheDocument();
        unmount();
      }
      expectWebKitUnasked();
    });

    it("gives up on an app that never answers: 30 seconds at iOS's prompt, 6 once allowed or when it won't even say", async () => {
      vi.useFakeTimers();
      install();
      installApp({ status: async () => ({ state: "prompt" }), locate: never });
      await tapUseMyLocation();
      await vi.advanceTimersByTimeAsync(29_999);
      expect(screen.getByText("Finding where you are…")).toBeInTheDocument();
      await vi.advanceTimersByTimeAsync(1);
      expectNoLocation();

      installApp({ locate: never });
      screen.getByRole("button", { name: "Try again" }).click();
      await vi.advanceTimersByTimeAsync(5999);
      expect(screen.getByText("Finding where you are…")).toBeInTheDocument();
      await vi.advanceTimersByTimeAsync(1);
      expectNoLocation();

      installApp({ status: never });
      screen.getByRole("button", { name: "Try again" }).click();
      await vi.advanceTimersByTimeAsync(5999);
      expect(screen.getByText("Finding where you are…")).toBeInTheDocument();
      await vi.advanceTimersByTimeAsync(1);
      expectNoLocation();
      expectWebKitUnasked();
    });

    it("never lets an app slow to say whether it may look replace a category picked by hand meanwhile", async () => {
      install();
      let say!: (v: unknown) => void;
      const app = installApp({ status: () => new Promise((resolve) => { say = resolve; }) });
      render(BestCard, { person: "", version: 0, lookup: true });
      await pickCategory(picker()!, "Travel");
      expect(await screen.findByText("Travel Card")).toBeInTheDocument();
      say({ state: "granted" });
      await new Promise((r) => setTimeout(r, 50));
      expect(app.located()).toBe(0);
      expect(screen.getByText("Travel Card")).toBeInTheDocument();
      expect(lastAsked().get("category")).toBe("Travel");
    });

    it("in a build that can't give the location, offers nothing and asks for no location", async () => {
      install({ permission: "prompt" });
      installApp({ location: false });
      render(BestCard, { person: "", version: 0, lookup: true });
      expect(await screen.findByText("Everyday Card")).toBeInTheDocument();
      await new Promise((r) => setTimeout(r, 20));
      expectWebKitUnasked();
      expect(screen.queryByText(/Find the store|No store found|Finding where|Couldn’t get/)).toBeNull();
      expect(screen.queryByRole("button", { name: "Use my location" })).toBeNull();
      expect(picker()).toBeInTheDocument();
      expect(calls(/maptoken/)).toHaveLength(0);
      expect(document.querySelector(SCRIPT)).toBeNull();
    });

    it("sends Runway's server neither the app's location nor the places", async () => {
      const set = vi.spyOn(Storage.prototype, "setItem");
      install();
      installApp();
      render(BestCard, { person: "", version: 0, lookup: true });
      await screen.findByText("Fresh Fields Market · Groceries");
      await screen.findByText("Grocery Card");
      const sent = JSON.stringify(vi.mocked(api).mock.calls);
      for (const said of ["Fresh Fields", "FoodMarket", String(AT.latitude), String(AT.longitude), "0.012", "0.045", "latitude", "accuracy"])
        expect(sent).not.toContain(said);
      expect(calls(/maptoken/)).toEqual([["/api/churning/maptoken", { keep: true }]]);
      expect(set).not.toHaveBeenCalled();
    });
  });
});

describe("the top three", () => {
  const row = (id: number, product: string, over = {}) => ({ id, owner: "Alex", product, issuer: "chase", multiplier: 2, currency: "points", cents: 1, return_pct: 2, value: null,
    bonus: null, needs_portal: false, portal_name: null, portal_option: null, note: null, ...over });
  const five = (fourth = {}) => [row(5, "Summit"), row(2, "Lantern"), row(4, "Orchard"), row(1, "Harbor", fourth), row(3, "Meadow")];
  const shown = () => screen.getAllByRole("listitem").map((li) => li.textContent);

  it("shows only the first three of five cards, in the server's order", async () => {
    vi.mocked(api).mockResolvedValue({ cards: five() } as never);
    render(BestCard, { person: "", version: 0, showOwner: false });
    await screen.findByText("Summit");
    expect(shown()).toHaveLength(3);
    ["Summit", "Lantern", "Orchard"].forEach((p, i) => expect(shown()[i]).toContain(p));
    expect(screen.queryByText("Harbor")).not.toBeInTheDocument();
  });

  it("still names a card short of its bonus when it's ranked fourth", async () => {
    vi.mocked(api).mockResolvedValue({ cards: five({ bonus: { remaining: 500, deadline: "2026-09-01" } }) } as never);
    render(BestCard, { person: "", version: 0, showOwner: false });
    expect(await screen.findByText("Harbor")).toBeInTheDocument();
    expect(screen.getByText("Harbor").closest("p")).toHaveTextContent("to hit its bonus");
    expect(shown()).toHaveLength(3);
  });

  it("still offers the portal when only a fourth-ranked card has a portal-only rate", async () => {
    vi.mocked(api).mockImplementation((async (path: string) => ({ cards: five(path.includes("category=Trips")
      ? { portal_option: { multiplier: 10, return_pct: 10, portal_name: "Some Travel", value: null, note: "" } } : {}) })) as never);
    render(BestCard, { person: "", version: 0, showOwner: false });
    await screen.findByText("Summit");
    await pickCategory(screen.getByLabelText(/^Category of the purchase(:|$)/), "Trips");
    expect(await screen.findByLabelText("I'll book through the issuer's travel portal")).toBeInTheDocument();
  });

  it("still shows owners when the second person's card is ranked fourth", async () => {
    vi.mocked(api).mockResolvedValue({ cards: five({ owner: "Sam" }) } as never);
    render(BestCard, { person: "", version: 0 });
    await screen.findByText("Summit");
    expect(shown()[0]).toContain("· Alex");
  });
});

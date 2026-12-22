// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { appLocation, appLocationState, hasLocationBridge, parseAppLocation, parseLocationState } from "./locationBridge";

const AT = { latitude: 0.0123, longitude: 0.0456, accuracy: 12 };   // a made-up spot in the sea

function install(post: (m: unknown) => Promise<unknown>) {
  (window as unknown as { webkit: unknown }).webkit = { messageHandlers: { runwayLocation: { postMessage: post } } };
}
afterEach(() => { delete (window as unknown as { webkit?: unknown }).webkit; });

describe("the location bridge", () => {
  it("is absent outside the app, and refuses calls", async () => {
    expect(hasLocationBridge()).toBe(false);
    await expect(appLocationState()).rejects.toThrow(/iPhone app/);
    await expect(appLocation()).rejects.toThrow(/iPhone app/);
  });

  it("posts each message as the contract says and returns the answer", async () => {
    const post = vi.fn(async (m: unknown) => ((m as { op: string }).op === "status" ? { state: "prompt" } : AT));
    install(post);
    expect(hasLocationBridge()).toBe(true);
    expect(await appLocationState()).toBe("prompt");
    expect(await appLocation()).toEqual(AT);
    expect(post.mock.calls).toEqual([[{ op: "status" }], [{ op: "locate" }]]);
  });

  it("passes on a refusal, and rejects a reply it can't read", async () => {
    install(async () => { throw new Error("Not available here."); });
    await expect(appLocation()).rejects.toThrow("Not available here.");
    install(async () => ({ nope: 1 }));
    await expect(appLocationState()).rejects.toThrow(/couldn't read/);
    await expect(appLocation()).rejects.toThrow(/couldn't read/);
  });

  it("checks a status", () => {
    for (const state of ["granted", "prompt", "denied"]) expect(parseLocationState({ state })).toBe(state);
    for (const bad of [null, undefined, "granted", {}, { state: "always" }, { state: 1 }]) expect(parseLocationState(bad)).toBeNull();
  });

  it("checks a location", () => {
    expect(parseAppLocation({ ...AT, altitude: 3 })).toEqual(AT);
    expect(parseAppLocation({ error: "denied" })).toEqual({ error: "denied" });
    expect(parseAppLocation({ error: "unavailable" })).toEqual({ error: "unavailable" });
    for (const bad of [null, "here", {}, { error: "lost" }, { error: null, ...AT }, { latitude: 0.0123, longitude: 0.0456 }, { ...AT, latitude: "0.0123" },
      { ...AT, latitude: 91 }, { ...AT, longitude: -181 }, { ...AT, latitude: Number.NaN }, { ...AT, accuracy: -1 }, { ...AT, accuracy: Infinity }])
      expect(parseAppLocation(bad)).toBeNull();
  });
});

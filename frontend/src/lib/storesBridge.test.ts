// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { hasStoresBridge, parseStoresStatus, setCartaEvery, storeImport, storeSignIn, storeSignOut, storesStatus, subscribeStores, STORES_EVENT } from "./storesBridge";

const STATUS = {
  running: null, cartaEvery: 7,
  stores: [
    { id: "amazon", name: "Amazon", state: "signedIn", progress: null, last: { ok: true, at: "2026-01-02T03:04:05Z", message: "3 orders" } },
    { id: "carta", name: "Carta", state: "notSetUp", progress: null, last: null },
  ],
};

function install(post: (m: unknown) => Promise<unknown>) {
  (window as unknown as { webkit: unknown }).webkit = { messageHandlers: { runwayStores: { postMessage: post } } };
}
afterEach(() => { delete (window as unknown as { webkit?: unknown }).webkit; });

describe("the stores bridge", () => {
  it("is absent outside the app, and refuses calls", async () => {
    expect(hasStoresBridge()).toBe(false);
    await expect(storesStatus()).rejects.toThrow(/iPhone app/);
  });

  it("is present when the handler is", () => {
    install(async () => STATUS);
    expect(hasStoresBridge()).toBe(true);
  });

  it("posts each message as the contract says and returns the status", async () => {
    const post = vi.fn(async (_m: unknown) => STATUS);
    install(post);
    await storesStatus(); await storeSignIn("target"); await storeImport("all"); await storeImport("amazon"); await storeSignOut("costco"); await setCartaEvery(30);
    expect(post.mock.calls.map((c) => c[0])).toEqual([
      { op: "status" }, { op: "signIn", store: "target" }, { op: "import", store: "all" }, { op: "import", store: "amazon" },
      { op: "signOut", store: "costco" }, { op: "setCartaEvery", days: 30 },
    ]);
    expect(await storesStatus()).toEqual(STATUS);
  });

  it("passes on a refusal, and rejects a reply that isn't a status", async () => {
    install(async () => { throw new Error("Sign-in was cancelled"); });
    await expect(storeSignIn("amazon")).rejects.toThrow("Sign-in was cancelled");
    install(async () => ({ nope: 1 }));
    await expect(storesStatus()).rejects.toThrow(/couldn't read/);
  });

  it("validates a status", () => {
    expect(parseStoresStatus(STATUS)).toEqual(STATUS);
    expect(parseStoresStatus(null)).toBeNull();
    expect(parseStoresStatus({ ...STATUS, cartaEvery: 3 })).toBeNull();
    expect(parseStoresStatus({ ...STATUS, running: "ebay" })).toBeNull();
    expect(parseStoresStatus({ ...STATUS, stores: "x" })).toBeNull();
    expect(parseStoresStatus({ ...STATUS, stores: [{ ...STATUS.stores[0], state: "weird" }] })).toBeNull();
    expect(parseStoresStatus({ ...STATUS, stores: [{ ...STATUS.stores[0], last: { ok: "yes", at: "x", message: "y" } }] })).toBeNull();
    expect(parseStoresStatus({ ...STATUS, running: "costco" })?.running).toBe("costco");
  });

  it("follows the shell's events, ignores malformed ones, and stops", () => {
    const seen = vi.fn();
    const stop = subscribeStores(seen);
    window.dispatchEvent(new CustomEvent(STORES_EVENT, { detail: STATUS }));
    window.dispatchEvent(new CustomEvent(STORES_EVENT, { detail: { bogus: true } }));
    window.dispatchEvent(new CustomEvent(STORES_EVENT));
    expect(seen).toHaveBeenCalledTimes(1);
    expect(seen).toHaveBeenCalledWith(STATUS);
    stop();
    window.dispatchEvent(new CustomEvent(STORES_EVENT, { detail: STATUS }));
    expect(seen).toHaveBeenCalledTimes(1);
  });
});

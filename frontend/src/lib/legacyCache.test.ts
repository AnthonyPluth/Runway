// @vitest-environment jsdom
// What the removed app lock left on a device (lib/legacyCache.ts) is deleted, and deleting it never fails the app.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { forgetDevice } from "./legacyCache";

/** A fake IndexedDB whose deleteDatabase answers with `outcome` (or never, for "blocked"). */
function fakeIndexedDB(outcome: "success" | "error" | "blocked" = "success") {
  const deleteDatabase = vi.fn(() => {
    const r = {} as IDBOpenDBRequest;
    if (outcome !== "blocked") queueMicrotask(() => (outcome === "success" ? r.onsuccess : r.onerror)?.call(r, new Event(outcome)));
    return r;
  });
  vi.stubGlobal("indexedDB", { deleteDatabase });
  return deleteDatabase;
}

beforeEach(() => {
  localStorage.setItem("runway.lock", JSON.stringify({ on: true, idle: 60 }));
  localStorage.setItem("runway.lock.user", "00112233445566778899aabbccddeeff");
  localStorage.setItem("runway.other", "kept");
});
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); localStorage.clear(); });

describe("forgetDevice", () => {
  it("deletes the lock's encrypted cache and its notes on the device, and nothing else", async () => {
    const deleteDatabase = fakeIndexedDB();
    await forgetDevice();
    expect(deleteDatabase).toHaveBeenCalledExactlyOnceWith("runway-cache");
    expect(localStorage.getItem("runway.lock")).toBeNull();
    expect(localStorage.getItem("runway.lock.user")).toBeNull();
    expect(localStorage.getItem("runway.other")).toBe("kept");
  });

  it("resolves when the delete fails, and doesn't wait for one another tab holds up", async () => {
    fakeIndexedDB("error");
    await expect(forgetDevice()).resolves.toBeUndefined();
    fakeIndexedDB("blocked");
    let settled = false;
    void forgetDevice().then(() => { settled = true; });   // (signing out races it against a second)
    expect(localStorage.getItem("runway.lock")).toBeNull();
    await new Promise((r) => setTimeout(r, 0));
    expect(settled).toBe(false);   // still waiting on the other tab: nothing here awaits it but that race
  });

  it("doesn't throw without IndexedDB, or where reaching storage throws (blocked storage, a private window)", async () => {
    vi.stubGlobal("indexedDB", undefined);
    await expect(forgetDevice()).resolves.toBeUndefined();
    expect(localStorage.getItem("runway.lock")).toBeNull();
    vi.stubGlobal("indexedDB", { deleteDatabase: () => { throw new DOMException("denied", "SecurityError"); } });
    vi.spyOn(Storage.prototype, "removeItem").mockImplementation(() => { throw new DOMException("denied", "SecurityError"); });
    await expect(forgetDevice()).resolves.toBeUndefined();
    Object.defineProperty(window, "indexedDB", { configurable: true, get: () => { throw new DOMException("denied", "SecurityError"); } });
    try { await expect(forgetDevice()).resolves.toBeUndefined(); }
    finally { Reflect.deleteProperty(window, "indexedDB"); }
  });

  it("runs on a 401 (the sign-in is gone)", async () => {
    const deleteDatabase = fakeIndexedDB();
    window.dispatchEvent(new CustomEvent("runway:signed-out", { cancelable: true, detail: { background: true } }));
    expect(deleteDatabase).toHaveBeenCalledWith("runway-cache");
    expect(localStorage.getItem("runway.lock")).toBeNull();
  });
});

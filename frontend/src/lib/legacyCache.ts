// What the removed app lock (Face ID, Touch ID or a passkey before Runway showed anything) left on a device: its note
// in localStorage that the lock was on (and the id its passkeys were made under), and the IndexedDB database that held
// its encrypted cache. Nothing reads them any more, and the cache's rows can't be opened again (half of their key was
// the server's, which is gone), so they're deleted: at every launch, on signing out and on a 401, as they always were
// for a device without the lock. Best effort: storage may be missing or blocked (a private window), and nothing here
// throws or holds up the app.
const DB = "runway-cache";
const KEYS = ["runway.lock", "runway.lock.user"];

/** Delete what the app lock left on this device. Resolves once the database is gone (or couldn't be: never rejects). */
export function forgetDevice(): Promise<void> {
  for (const k of KEYS) {
    try { localStorage.removeItem(k); } catch { /* storage blocked: there's nothing in it to remove */ }
  }
  return new Promise<void>((done) => {
    try {
      if (typeof indexedDB === "undefined" || !indexedDB) { done(); return; }
      const r = indexedDB.deleteDatabase(DB);
      r.onsuccess = () => done();
      r.onerror = () => done();
      // (blocked: another tab still holds it open; the delete goes ahead once it lets go, and signing out waits a second at most)
    } catch { done(); }
  });
}

if (typeof window !== "undefined") {
  // A 401: the sign-in is gone, and so is anything the device kept for it.
  window.addEventListener("runway:signed-out", () => { void forgetDevice(); });
}

// The iPhone app's store imports (Amazon, Target, Costco, Carta), driven over the native bridge its shell provides:
// `window.webkit.messageHandlers.runwayStores.postMessage(msg)` answers with a Promise of the new status (and rejects
// with an Error when the phone refuses or fails). The shell also fires a `runway-stores` event on window whenever
// anything changes (progress, state). Outside that app there is no bridge, and nothing here does anything.

export type StoreId = "amazon" | "target" | "costco" | "carta";
export type StoreState = "notSetUp" | "signedIn" | "needsSignIn" | "importing";
export interface StoreStatus {
  id: StoreId; name: string; state: StoreState; progress: string | null;
  last: { ok: boolean; at: string; message: string } | null;
}
export interface StoresStatus { running: StoreId | null; cartaEvery: 1 | 7 | 30; stores: StoreStatus[] }

type Message = { op: "status" } | { op: "signIn" | "signOut"; store: StoreId } | { op: "import"; store: StoreId | "all" } | { op: "setCartaEvery"; days: 1 | 7 | 30 };
type Handler = { postMessage(msg: Message): Promise<unknown> };

export const STORES_EVENT = "runway-stores";
const IDS: readonly string[] = ["amazon", "target", "costco", "carta"];
const STATES: readonly string[] = ["notSetUp", "signedIn", "needsSignIn", "importing"];

const handler = (): Handler | undefined => (globalThis as { webkit?: { messageHandlers?: { runwayStores?: Handler } } }).webkit?.messageHandlers?.runwayStores;

/** Whether the page runs inside the iPhone app (the bridge is there). */
export const hasStoresBridge = (): boolean => !!handler();

const isObj = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null;

function parseStore(v: unknown): StoreStatus | null {
  if (!isObj(v) || typeof v.id !== "string" || !IDS.includes(v.id) || typeof v.name !== "string" || typeof v.state !== "string" || !STATES.includes(v.state)) return null;
  if (v.progress != null && typeof v.progress !== "string") return null;
  let last: StoreStatus["last"] = null;
  if (v.last != null) {
    const l = v.last;
    if (!isObj(l) || typeof l.ok !== "boolean" || typeof l.at !== "string" || typeof l.message !== "string") return null;
    last = { ok: l.ok, at: l.at, message: l.message };
  }
  return { id: v.id as StoreId, name: v.name, state: v.state as StoreState, progress: (v.progress as string | null | undefined) ?? null, last };
}

/** A status the shell sent, checked: null when it isn't the shape the bridge promises (so it is ignored). */
export function parseStoresStatus(v: unknown): StoresStatus | null {
  if (!isObj(v) || !Array.isArray(v.stores)) return null;
  if (v.running !== null && !(typeof v.running === "string" && IDS.includes(v.running))) return null;
  if (v.cartaEvery !== 1 && v.cartaEvery !== 7 && v.cartaEvery !== 30) return null;
  const stores = v.stores.map(parseStore);
  if (stores.some((s) => !s)) return null;
  return { running: v.running as StoreId | null, cartaEvery: v.cartaEvery, stores: stores as StoreStatus[] };
}

async function call(msg: Message): Promise<StoresStatus> {
  const h = handler();
  if (!h) throw new Error("Store imports are only in the iPhone app");
  const out = parseStoresStatus(await h.postMessage(msg));
  if (!out) throw new Error("The app sent a reply Runway couldn't read");
  return out;
}

export const storesStatus = () => call({ op: "status" });
export const storeSignIn = (store: StoreId) => call({ op: "signIn", store });
export const storeImport = (store: StoreId | "all") => call({ op: "import", store });
export const storeSignOut = (store: StoreId) => call({ op: "signOut", store });
export const setCartaEvery = (days: 1 | 7 | 30) => call({ op: "setCartaEvery", days });

/** Calls `fn` with each valid status the shell announces; malformed events are ignored. Returns how to stop. */
export function subscribeStores(fn: (s: StoresStatus) => void): () => void {
  const on = (e: Event) => { const s = parseStoresStatus((e as CustomEvent).detail); if (s) fn(s); };
  window.addEventListener(STORES_EVENT, on);
  return () => window.removeEventListener(STORES_EVENT, on);
}

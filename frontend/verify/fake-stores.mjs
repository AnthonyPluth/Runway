// A stand-in for the iPhone app's native store bridge (window.webkit.messageHandlers.runwayStores, see
// frontend/src/lib/storesBridge.ts), for a flow with "fake_stores": true. It answers every message with one canned status
// that shows the card's four states at once, with made-up values. Run in the page before the app (an init script), so it
// stands alone: no imports, nothing from this file's scope. The times come from the page's own (frozen) clock.
export function installFakeStores() {
  const ago = (ms) => new Date(Date.now() - ms).toISOString();
  const status = {
    running: "costco",
    cartaEvery: 7,
    stores: [
      { id: "amazon", name: "Amazon", state: "signedIn", progress: null, last: { ok: true, at: ago(2 * 3600e3), message: "38 orders · 4 newly matched" } },
      { id: "target", name: "Target", state: "needsSignIn", progress: null, last: null },
      { id: "costco", name: "Costco", state: "importing", progress: "Reading Costco receipts, 2 of 6…", last: null },
      { id: "carta", name: "Carta", state: "notSetUp", progress: null, last: null },
    ],
  };
  globalThis.webkit = { messageHandlers: { runwayStores: { postMessage: async () => JSON.parse(JSON.stringify(status)) } } };
}

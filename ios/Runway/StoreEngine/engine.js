// The iPhone app's host for the store importers (importers/amazon.js, target.js, costco.js, carta.js): what they need from
// their host (runway, store and AppPage), made of calls to the app (StoreEngine.swift).
//
// - runway(path, body): the app posts it to the person's own Runway, /api/ext/... only, with the app's sign-in.
// - AppPage: a store's page in a web view of the app's own, with that store's sign-in (its own website data store). Every
//   address is checked here with storeUrl (stores.js), and again by the app, which also keeps each store to its own site.
// - store: the few values the Target importer keeps between imports.
//
// Nothing here can reach the network: the page's CSP refuses it, so every request goes through the app.
/* global storeUrl, checkedArgs, summary, importAmazon, importTarget, importCostco, importCarta -- from importers/ */
/* exported runway, store -- what the importers expect of their host (AppPage is passed to them) */
"use strict";

const app = (msg) => window.webkit.messageHandlers.runwayEngine.postMessage(msg);

// What the importers expect of runway(): Runway's reply, or an error with its message and code.
async function runway(path, body) {
  if (typeof path !== "string" || !path.startsWith("/api/ext/")) throw new Error("Runway won't call that address.");
  const res = await app({ op: "runway", path, body: body || {} });
  const data = res && typeof res.data === "object" && res.data !== null ? res.data : {};
  // 401: the app has already renewed its token once if Runway refused it (`login` in the reply); without `login`, this Runway
  // read the app's token as the extension's key, so it doesn't take store imports from the app yet.
  if (res && res.status === 401) {
    throw Object.assign(new Error(data.login ? "Sign in to Runway again."
      : "This Runway doesn't take store imports from the app yet. Update Runway, then import again."), { code: data.code });
  }
  if (!res || !(res.status >= 200 && res.status < 300)) {
    throw Object.assign(new Error(data.error || `Runway answered ${res ? res.status : 0}.`), { code: data.code });
  }
  return data;
}

// A small key-value store (get and set), for the Target importer's own values (the app keeps only the names it knows).
const store = {
  async get(keys) { return (await app({ op: "storeGet", keys: [].concat(keys) })) || {}; },
  async set(values) { await app({ op: "storeSet", values }); },
};

// A store's page, as the importers expect a page: a web view that's never hidden from the store (`hidden` is false, as for a
// tab), whose sign-in page the app shows you when the import needs it.
class AppPage {
  static async open(url) {
    const r = await app({ op: "open", url: storeUrl(url) });
    return new AppPage(r.page, r.url);
  }
  constructor(id, url) { this.id = id; this.url = url || ""; this.hidden = false; }
  async run(cmd, ...args) {
    const r = await app({ op: "run", page: this.id, cmd, args: checkedArgs(cmd, args) });
    this.url = r.url || this.url;
    return r.result;
  }
  async navigate(url) { this.url = (await app({ op: "navigate", page: this.id, url: storeUrl(url) })).url || this.url; }
  async refresh() { this.url = (await app({ op: "url", page: this.id })).url || this.url; }
  // Kept for you to sign in to: the import that stopped here starts again once you're through.
  async signIn(site, robot = false) {
    await app({ op: "signIn", page: this.id, robot: !!robot });
    return Object.assign(new Error(robot ? `Answer ${site}'s robot check to carry on.` : `Sign in to ${site} to carry on.`), { needsSignIn: true });
  }
  async close() { await app({ op: "close", page: this.id }); }
}

const IMPORTERS = { amazon: importAmazon, target: importTarget, costco: importCostco, carta: importCarta };

// One store's import, for one store: the result the Stores card shows.
async function runImport(retailer) {
  const importer = IMPORTERS[retailer];
  if (!importer) return { ok: false, message: "Not a store Runway reads." };
  const progress = (message) => { app({ op: "progress", message: String(message) }).catch(() => {}); };   // a dropped line of progress is harmless
  try {
    const r = await importer(progress, AppPage);
    return { ok: true, message: summary(r) };
  } catch (e) {
    return { ok: false, needsSignIn: !!(e && e.needsSignIn), message: String((e && e.message) || e) };
  }
}

window.runwayEngine = Object.freeze({ runImport });

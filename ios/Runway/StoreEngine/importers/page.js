// What the importers do inside a store's page. Each function is self-contained: the iPhone app runs it in the store's
// web view (StoreEngine.swift's `callAsyncJavaScript`).

function pageHtml() { return { url: location.href, html: document.documentElement.outerHTML }; }

async function pageFetch(url, init) {
  try {
    if (new URL(url, location.href).protocol !== "https:") throw new Error("not an https address");
    const res = await fetch(url, { credentials: "include", signal: AbortSignal.timeout(45000), ...init });
    return { ok: res.ok, status: res.status, url: res.url, text: await res.text() };
  } catch (e) {
    return { ok: false, status: 0, url, text: "", error: String(e && e.message || e) };
  }
}

function pageGo(url) {
  if (new URL(url, location.href).protocol !== "https:") throw new Error("not an https address");   // never javascript:
  setTimeout(() => { location.href = url; }, 0);
  return true;
}

// Target's order API and its key, as target.com's own orders page called it (or as its page settings give it).
function targetDiscover(fallbackBase) {
  // its sign-in token too, for its APIs that want it as a header rather than a cookie
  const token = (document.cookie.match(/(?:^|;\s*)accessToken=([^;]+)/) || [])[1] || null;
  const seen = performance.getEntriesByType("resource").map((e) => e.name).filter((u) => u.includes("guest_order_aggregations"));
  for (const u of seen) {
    try {
      const url = new URL(u);
      const at = url.pathname.indexOf("/guest_order_aggregations/");
      const base = url.origin + url.pathname.slice(0, at) + "/guest_order_aggregations/v1";
      const key = url.searchParams.get("key");
      if (key) return { base, key, from: "page", token };
    } catch (_) { /* keep looking */ }
  }
  // Target's other APIs (post_orders and the like) take the same key.
  for (const u of performance.getEntriesByType("resource").map((e) => e.name)) {
    try {
      const url = new URL(u);
      const key = url.hostname === "api.target.com" && url.searchParams.get("key");
      if (key) return { base: fallbackBase, key, from: "page", token };
    } catch (_) { /* keep looking */ }
  }
  const html = document.documentElement.innerHTML;
  const m = html.match(/"apiKey"\s*:\s*"([0-9a-f]{32,64})"/i) || html.match(/[?&]key=([0-9a-f]{32,64})/i);
  return { base: fallbackBase, key: m ? m[1] : null, from: m ? "settings" : null, token, signedIn: !/login|signin/i.test(location.pathname) };
}

// The target.com data addresses this page called that mention an order (its order details page calling for its items).
function targetCalls(order) {
  const seen = performance.getEntriesByType("resource")
    .filter((e) => e.initiatorType === "fetch" || e.initiatorType === "xmlhttprequest")
    .map((e) => e.name)
    .filter((u) => {
      try { return /(^|\.)target\.com$/.test(new URL(u).hostname) && (u.includes(order) || u.includes(encodeURIComponent(order))); }
      catch (_) { return false; }
    });
  return [...new Set(seen)];
}

// Carta: the data addresses the page has used, JSON embedded in the page, and links to other pages of Carta's app (not of
// carta.com's public site, which the app's pages link to as well).
function cartaLook() {
  const host = (u) => { try { return new URL(u, location.href).hostname; } catch (_) { return ""; } };
  const used = performance.getEntriesByType("resource")
    .filter((e) => (e.initiatorType === "fetch" || e.initiatorType === "xmlhttprequest") && /(^|\.)carta\.com$/.test(host(e.name)))
    .map((e) => e.name);
  const embedded = [...document.querySelectorAll('script[type="application/json"], script#__NEXT_DATA__')]
    .map((s) => s.textContent).filter((t) => t && t.length < 3000000);
  const links = [...document.querySelectorAll("a[href]")].map((a) => a.href).filter((u) => host(u) === "app.carta.com");
  return { url: location.href, used: [...new Set(used)], embedded, links: [...new Set(links)],
           signedOut: /\/(login|signin|accounts\/login)/i.test(location.pathname) };
}

// Costco: costco.com's account page keeps the sign-in it signs its order requests with in localStorage. Only whether
// it's there (and still good) goes back to the extension: the values themselves are read (and used) right here.
// The token lasts fifteen minutes, and the page swaps in a new one as it loads, so one left over from your last visit
// is `stale`: there, but no use until the page has renewed it.
function costcoState(storage) {
  const names = (() => { try { return Object.keys(localStorage); } catch (_) { return []; } })();
  const flat = (k) => String(k).toLowerCase().replace(/[^a-z0-9]/g, "");
  // The stored key as Runway named it, or the same name in other letters or punctuation (idToken, id_token).
  const find = (key) => names.includes(key) ? key : names.find((n) => flat(n) === flat(key)) || key;
  const get = (key) => { try { return localStorage.getItem(find(key)); } catch (_) { return null; } };
  const entries = Object.values(storage || {});
  const present = entries.every(([key]) => !!get(key));
  const expired = entries.some(([key, prefix]) => {
    if (!prefix || !get(key)) return false;   // only the header with a "Bearer " in front is a token that runs out
    try {
      const claims = JSON.parse(atob(get(key).split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
      return typeof claims.exp === "number" && claims.exp * 1000 - Date.now() < 120000;
    } catch (_) { return false; }
  });
  const link = [...document.querySelectorAll('a[href*="ordersandpurchases"]')].map((a) => a.href)[0] || null;
  // Names only, never values: what the extension tells you when the sign-in can't be found. The page's own keys are
  // listed only if they look like a sign-in's (and with long numbers, which could be an id, blanked).
  const missing = entries.filter(([key]) => !get(key)).map(([key]) => key);
  return { url: location.href, link, ready: present && !expired, stale: present && expired, missing,
           keys: names.filter((n) => /token|auth|client/i.test(n)).slice(0, 10).map((n) => n.slice(0, 40).replace(/\d{3,}/g, "#")),
           signedOut: /\/(LogonForm|LogoffView)|signin\.costco\.com/i.test(location.href) };
}

// One request to Costco's order service, signed the way costco.com's own page signs it: `storage` says which stored
// value goes in which header. No cookies go with it (the site's own requests carry none: its sign-in is the header).
async function costcoFetch(url, init, storage) {
  try {
    const u = new URL(url, location.href);
    if (u.protocol !== "https:") throw new Error("not an https address");
    const headers = { ...((init && init.headers) || {}) };
    for (const [header, [key, prefix]] of Object.entries(storage || {})) {
      // (the same lookup as costcoState's: each is run in the page on its own, so they can't share a helper)
      const names = Object.keys(localStorage), flat = (k) => String(k).toLowerCase().replace(/[^a-z0-9]/g, "");
      const value = localStorage.getItem(names.includes(key) ? key : names.find((n) => flat(n) === flat(key)) || key);
      if (!value) return { ok: false, status: 0, url, text: "", signedOut: true, error: "not signed in" };
      headers[header] = (prefix || "") + value;
    }
    const res = await fetch(u.href, { signal: AbortSignal.timeout(45000), ...init, credentials: "omit", headers });
    return { ok: res.ok, status: res.status, url: res.url, text: await res.text() };
  } catch (e) {
    return { ok: false, status: 0, url, text: "", error: String(e && e.message || e) };
  }
}

// name -> [function, world it runs in]. StoreEngine.swift wraps the script and calls PAGE_COMMANDS[name][0] in the store page.
/* exported PAGE_COMMANDS */
const PAGE_COMMANDS = {
  html: [pageHtml, "ISOLATED"],
  fetch: [pageFetch, "ISOLATED"],
  go: [pageGo, "ISOLATED"],
  discover: [targetDiscover, "MAIN"],
  calls: [targetCalls, "MAIN"],
  look: [cartaLook, "ISOLATED"],
  costcoState: [costcoState, "ISOLATED"],
  costcoFetch: [costcoFetch, "ISOLATED"],
};

// Stand-ins for Which card?'s store lookup (#751), for a flow with "fake_maps": true: the browser's location and Apple's
// MapKit JS, so the lookup runs end to end with made-up places and no request ever reaching Apple (CI has no key, and a
// verify run never calls a live service). The location is a made-up spot in the sea a little off Null Island (0°, 0°),
// where there is no store.
//
// - The location (an init script, installFakeLocation): its permission starts at "prompt", as the first time on a phone.
//   Asking for it then waits, as the browser's prompt does, until the next click anywhere on the page: a flow's stand-in
//   for tapping Allow. From then on, until the page is opened again, it's "granted" and answered at once, except the
//   second time it's asked for (LOST), which the browser answers at once with "can't find it" (code 2).
// - Apple's script (MAPKIT_URL, the address storeLookup.ts loads) is answered with MAPKIT_STAND_IN: a `mapkit` with init,
//   Coordinate and PointsOfInterestSearch, whose search asks SEARCH_URL with the token Runway signed. That request is
//   answered with the next of REPLIES (nothing nearby, then one store clearly nearest, then a few close together), and
//   with a 401 (a console error, so the flow fails) when the token isn't one MapKit JS would take for this page
//   (tokenProblem). It goes through the page's Content-Security-Policy as Apple's own requests do.
// - Any other request to Apple's MapKit hosts is aborted before it's sent.
export const MAPKIT_URL = "https://cdn.apple-mapkit.com/mk/x/mapkit.core.js";
export const SEARCH_URL = "https://api.apple-mapkit.com/runway-verify/search";
const APPLE = /^https:\/\/([\w-]+\.)*apple-mapkit\.com\//;

export const FAKE_SPOT = { latitude: 0.0123, longitude: 0.0456 };
/** `m` metres north of FAKE_SPOT. */
const north = (m) => ({ latitude: FAKE_SPOT.latitude + m / 111195, longitude: FAKE_SPOT.longitude });
const place = (name, kind, m) => ({ name, pointOfInterestCategory: kind, coordinate: north(m) });
/** What the searches answer, in turn (the last one again after that). Made-up places only. */
export const REPLIES = [
  { places: [] },
  { places: [place("Fresh Fields Market", "FoodMarket", 10), place("Corner Cafe", "Cafe", 60), place("Main St Fuel", "GasStation", 90)] },
  { places: [place("Fresh Fields Market", "FoodMarket", 12), place("Corner Cafe", "Cafe", 16), place("Main St Fuel", "GasStation", 30)] },
];

/** Which time the location is asked for it can't be found, counted from the page's opening. */
export const LOST = 2;

/** Run in the page before the app (an init script), so it stands alone: no imports, nothing from this file's scope. */
export function installFakeLocation({ spot, lost }) {
  let asked = 0;
  const status = Object.assign(new EventTarget(), { name: "geolocation", state: "prompt", onchange: null });
  const real = globalThis.navigator.permissions;
  const query = (d) => (d && d.name === "geolocation" ? Promise.resolve(status) : real.query(d));
  const answer = (ok) => ok({ timestamp: Date.now(), coords: { latitude: spot.latitude, longitude: spot.longitude, accuracy: 12,
    altitude: null, altitudeAccuracy: null, heading: null, speed: null } });
  const getCurrentPosition = (ok, fail) => {
    if (++asked === lost) { setTimeout(() => fail({ code: 2, message: "Position unavailable" }), 0); return; }
    if (status.state === "granted") { setTimeout(() => answer(ok), 0); return; }
    // The browser's prompt is up: the next click on the page allows it (after this one, should a click have asked).
    setTimeout(() => globalThis.document.addEventListener("click", () => {
      status.state = "granted";
      status.dispatchEvent(new Event("change"));
      answer(ok);
    }, { capture: true, once: true }), 0);
  };
  Object.defineProperty(globalThis.navigator, "permissions", { configurable: true, value: { query } });
  Object.defineProperty(globalThis.navigator, "geolocation", { configurable: true,
    value: { getCurrentPosition, watchPosition: () => 0, clearWatch: () => {} } });
}

/** Apple's script, as the stand-in serves it: it calls the script's data-callback once `mapkit` is there, as MapKit JS
 *  does. Its search asks for the token (MapKit JS's authorizationCallback) and sends it with the search. */
export const MAPKIT_STAND_IN = `(() => {
  const ready = document.currentScript && document.currentScript.dataset.callback;
  let authorize = null;
  window.mapkit = {
    init(options) { authorize = options.authorizationCallback; },
    Coordinate: function (latitude, longitude) { this.latitude = latitude; this.longitude = longitude; },
    PointsOfInterestSearch: function (options) {
      this.search = (done) => {
        if (!authorize || !options || typeof options.radius !== "number") { done(new Error("not set up")); return; }
        authorize((token) => fetch(${JSON.stringify(SEARCH_URL)} + "?token=" + encodeURIComponent(token))
          .then((r) => (r.ok ? r.json() : Promise.reject(new Error("refused"))))
          .then((reply) => done(null, reply), (e) => done(e)));
      };
    },
  };
  if (ready && typeof window[ready] === "function") window[ready]();
})();`;

const json64 = (part) => JSON.parse(Buffer.from(part, "base64url").toString("utf8"));
/** What's wrong with a MapKit JS token sent from a page at `origin` (null when nothing is): it must be an ES256 JWT with
 *  a key id, issued for MapKit JS, for exactly that origin, lasting 5 minutes. (The signature isn't checked: the stand-in
 *  doesn't have the public key. tests/test_churning_api.py checks it.) */
export function tokenProblem(token, origin) {
  const parts = typeof token === "string" ? token.split(".") : [];
  if (parts.length !== 3) return "no token";
  let header, claims;
  try { header = json64(parts[0]); claims = json64(parts[1]); } catch { return "a token that isn't a JWT"; }
  if (header.alg !== "ES256" || !header.kid) return "a token not signed with ES256 under a key id";
  if (claims.scope !== "mapkit_js") return `a token for ${claims.scope}, not mapkit_js`;
  if (!claims.iss) return "a token with no issuer (Team ID)";
  if (claims.origin !== origin) return `a token for ${claims.origin}, not this page's origin ${origin}`;
  if (claims.exp - claims.iat !== 300) return `a token lasting ${claims.exp - claims.iat}s, not 5 minutes`;
  return null;
}

/** Puts the stand-ins in a browser context (verify.mjs's prepareContext, and control.mjs's session for a fake_maps flow). */
export async function installFakeMaps(ctx) {
  await ctx.addInitScript(installFakeLocation, { spot: FAKE_SPOT, lost: LOST });
  const cors = { "Access-Control-Allow-Origin": "*" };
  let searches = 0;
  // Registered first, so the two after it (which Playwright tries first) answer what they know and this aborts the rest.
  await ctx.route(APPLE, (route) => route.abort("blockedbyclient"));
  await ctx.route((url) => url.href === MAPKIT_URL, (route) => route.fulfill({ status: 200, contentType: "text/javascript", headers: cors, body: MAPKIT_STAND_IN }));
  await ctx.route((url) => url.href.startsWith(`${SEARCH_URL}?`), (route) => {
    const req = route.request();
    const problem = tokenProblem(new URL(req.url()).searchParams.get("token"), req.headers().origin);
    if (problem) return route.fulfill({ status: 401, contentType: "application/json", headers: cors, body: JSON.stringify({ error: problem }) });
    const reply = REPLIES[Math.min(searches++, REPLIES.length - 1)];
    return route.fulfill({ status: 200, contentType: "application/json", headers: cors, body: JSON.stringify(reply) });
  });
}

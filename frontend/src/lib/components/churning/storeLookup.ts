// Which card?'s store lookup: where you are (the browser's location, or in the iPhone app the phone's, over
// locationBridge.ts; asked for once) and the places Apple Maps finds around it (MapKit JS's points-of-interest search,
// run in this page). The location and the places go from the browser to Apple only: all Runway's server is asked for is
// the MapKit JS token (GET /api/churning/maptoken), which carries neither, and nothing about a lookup is kept anywhere
// (no storage, no log).
//
// Apple's script is added to the page only here, when a lookup starts (never at page load, never with the lookup off).
// The page's Content-Security-Policy lets it in while the lookup is on (runway/server/handler.py, MAPKIT_ORIGINS): the
// app's own <script> carries the page's nonce, and 'strict-dynamic' trusts the script it adds.
import { api } from "$lib/api";
import { appLocation, appLocationState, hasLocationBridge } from "$lib/locationBridge";
import { hasStoresBridge } from "$lib/storesBridge";

// Apple's autoupdating address for the latest MapKit JS, as "Loading the latest version of MapKit JS" gives it
// (developer.apple.com/documentation/mapkitjs/loading-the-latest-version-of-mapkit-js).
export const MAPKIT_URL = "https://cdn.apple-mapkit.com/mk/x/mapkit.core.js";
export const SEARCH_RADIUS_M = 150;   // the places within this of you
export const LOCATE_MS = 5000;        // the browser's limit on finding the location, once it's allowed
export const LOOKUP_MS = 6000;        // the whole lookup gives up after this, once the location is allowed
export const ASK_MS = 30_000;         // the limit on the location when it isn't allowed yet, the prompt's time included
export const MAX_PLACES = 5;
export const CLEAR_ACCURACY_M = 50;   // a location this good or better can tell one store from the next

/** A place Apple found: its name, its kind (Apple's PointOfInterestCategory, "FoodMarket"; null when it has none) and
 *  how far it is from you, in metres. */
export interface Place { name: string; kind: string | null; distance: number }
export interface Found { places: Place[]; accuracy: number }

/** The location was refused (the browser's prompt, or its settings): Which card? then adds nothing. */
export class Blocked extends Error {}
/** The lookup couldn't finish (Apple's script or search failed or timed out, a reply that isn't what MapKit JS sends):
 *  Which card? says no store was found, with Try again. */
export class LookupFailed extends Error {}
/** The location didn't come (none in time, or the browser or the phone can't find it): Which card? says that, with Try again. */
export class NoLocation extends LookupFailed {}
/** Runway refused the token because this hour's lookups are used up (a 429): Which card? says so, without Try again. */
export class TooMany extends LookupFailed {}

export type Permission = "granted" | "prompt" | "denied";

/** The iPhone app's answer to whether it may use the location. It never shows a prompt, so it answers at once; one that
 *  doesn't within LOOKUP_MS, fails or can't be read is a NoLocation. */
async function appPermission(): Promise<Permission> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const limit = new Promise<never>((_, reject) => { timer = setTimeout(() => reject(new NoLocation("the app didn't answer")), LOOKUP_MS); });
  try {
    return await Promise.race([appLocationState(), limit]);
  } catch {
    throw new NoLocation("the app can't say whether it may use the location");
  } finally {
    clearTimeout(timer);
  }
}

/** Whether the browser gives the location without asking ("granted"), asks first ("prompt"; also when it can't say) or
 *  won't ("denied"). Asking this never shows the browser's prompt. `status` follows a change (null when there's none).
 *  In the iPhone app the app answers instead (a NoLocation when it doesn't); a build of it that can't give the location
 *  is "denied", since asking for it there would never be answered. */
export async function locationPermission(): Promise<{ state: Permission; status: PermissionStatus | null }> {
  if (hasLocationBridge()) return { state: await appPermission(), status: null };
  if (hasStoresBridge()) return { state: "denied", status: null };
  try {
    const status = await navigator.permissions.query({ name: "geolocation" });
    const state = status.state === "granted" || status.state === "denied" ? status.state : "prompt";
    return { state, status };
  } catch {
    return { state: "prompt", status: null };   // no Permissions API (or it doesn't know geolocation): ask on a tap
  }
}

/** Metres between two points on the earth (haversine). */
export function metres(a: { latitude: number; longitude: number }, b: { latitude: number; longitude: number }): number {
  const rad = (d: number) => (d * Math.PI) / 180;
  const h = Math.sin(rad(b.latitude - a.latitude) / 2) ** 2 +
    Math.cos(rad(a.latitude)) * Math.cos(rad(b.latitude)) * Math.sin(rad(b.longitude - a.longitude) / 2) ** 2;
  return 2 * 6371008.8 * Math.asin(Math.min(1, Math.sqrt(h)));
}

/** The places in a points-of-interest search's reply, nearest first, at most MAX_PLACES, each name once. A place
 *  without a name or a coordinate is left out; a reply that isn't one (no list of places) is a LookupFailed. */
export function nearest(reply: unknown, from: { latitude: number; longitude: number }): Place[] {
  const places = (reply as { places?: unknown } | null)?.places;
  if (!Array.isArray(places)) throw new LookupFailed("the search's reply has no places");
  const out: Place[] = [];
  for (const p of places as { name?: unknown; pointOfInterestCategory?: unknown; coordinate?: { latitude?: unknown; longitude?: unknown } }[]) {
    const name = typeof p?.name === "string" ? p.name.trim() : "";
    const latitude = p?.coordinate?.latitude, longitude = p?.coordinate?.longitude;
    if (!name || typeof latitude !== "number" || typeof longitude !== "number" || !Number.isFinite(latitude) || !Number.isFinite(longitude)) continue;
    const kind = typeof p.pointOfInterestCategory === "string" ? p.pointOfInterestCategory : null;
    out.push({ name, kind, distance: metres(from, { latitude, longitude }) });
  }
  out.sort((a, b) => a.distance - b.distance);
  const seen = new Set<string>();
  return out.filter((p) => !seen.has(p.name.toLowerCase()) && !!seen.add(p.name.toLowerCase())).slice(0, MAX_PLACES);
}

/** Whether one place is clearly the one you're in: the location is good to CLEAR_ACCURACY_M or better, and the nearest
 *  place is under half as far as the next (or is the only one). Otherwise Which card? asks where you are. */
export const clearlyNearest = (f: Found) =>
  f.places.length > 0 && f.accuracy <= CLEAR_ACCURACY_M && (f.places.length === 1 || f.places[0].distance < f.places[1].distance / 2);

// ---------------------------------------------------------------------------------------------------- MapKit JS

/** What of MapKit JS this uses (version 5's and 6's alike). */
interface MapKit {
  init(options: { authorizationCallback: (done: (token: string) => void) => void }): void;
  Coordinate: new (latitude: number, longitude: number) => unknown;
  PointsOfInterestSearch: new (options: { center: unknown; radius: number }) => {
    search(callback: (error: unknown, result: unknown) => void): unknown;
  };
}
const READY = "__runwayMapKitReady";   // the script's data-callback is this plus a number: a function on window, as MapKit JS calls it
let loading: Promise<MapKit> | null = null;
let attempts = 0;
let refused: ((e: TooMany) => void) | null = null;   // the lookup in progress: a 429 on a token MapKit JS asks for later ends it

const token = () => api<{ token: string }>("/api/churning/maptoken", { keep: true }).then((r) => r.token, (e: unknown) => {
  throw (e as { status?: unknown } | null)?.status === 429 ? new TooMany("this hour's lookups are used up") : e;   // api()'s ApiError
});

/** Apple's script, added once (with only its services library: a search draws no map), and MapKit JS set up with the
 *  token. A failed try is forgotten, so the next lookup tries again. One limit covers the whole try, the token's request
 *  included: a request or a script that neither answers nor fails would leave this pending for good, and every Try again
 *  with it, so after LOOKUP_MS the try is abandoned (its script and hook taken out, `loading` forgotten) and whatever it
 *  hears afterwards is ignored, so a late answer can't touch a newer try. */
function mapKit(): Promise<MapKit> {
  if (loading) return loading;
  const w = window as unknown as Record<string, unknown>;
  const hook = `${READY}${++attempts}`;
  let over = false;
  let script: HTMLScriptElement | undefined;
  let stalled: ReturnType<typeof setTimeout> | undefined;
  let fail: (e: unknown) => void = () => {};
  const attempt: Promise<MapKit> = new Promise<MapKit>((resolve, reject) => {
    fail = (e) => {
      if (over) return;
      over = true;
      clearTimeout(stalled);
      delete w[hook];
      script?.remove();
      if (loading === attempt) loading = null;
      reject(e);
    };
    stalled = setTimeout(() => fail(new LookupFailed("MapKit JS took too long to load")), LOOKUP_MS);
    (async () => {
      const first = await token();   // first, so a lookup that's off (404) or over its limit (429) never loads Apple's script
      if (over) return;
      const mk = await new Promise<MapKit>((loaded, failed) => {
        w[hook] = () => {
          delete w[hook];
          const found = w.mapkit as MapKit | undefined;
          if (typeof found?.PointsOfInterestSearch === "function") loaded(found);
          else failed(new LookupFailed("MapKit JS didn't load its search"));   // (version 6 calls back on a failure too)
        };
        script = document.createElement("script");
        script.src = MAPKIT_URL;
        script.async = true;
        script.crossOrigin = "anonymous";
        script.dataset.callback = hook;
        script.dataset.libraries = "services";
        // Apple asks for the page's nonce on its script ('strict-dynamic' already trusts it, as Plaid Link's)
        const nonce = document.querySelector<HTMLScriptElement>("script[nonce]")?.nonce;
        if (nonce) script.nonce = nonce;
        script.onerror = () => failed(new LookupFailed("MapKit JS didn't load"));
        document.head.append(script);
      });
      if (over) return;
      // MapKit JS asks again when the token runs out (it lasts 5 minutes): a fresh one each time after the first.
      let handed = false;
      mk.init({ authorizationCallback: (done) => {
        if (!handed) { handed = true; done(first); return; }
        token().then(done, (e) => {
          // a 429 ends the lookup in progress with "Too many lookups"; any other failure leaves the search to fail on its own limit, and Try again asks anew
          if (e instanceof TooMany) refused?.(e);
        });
      } });
      clearTimeout(stalled);
      over = true;   // done: nothing later is this try's to undo
      resolve(mk);
    })().catch(fail);
  });
  loading = attempt;
  attempt.catch(() => { if (loading === attempt) loading = null; });
  return attempt;
}

/** Where you are, and how far off that may be, in metres. */
type Here = Pick<GeolocationCoordinates, "latitude" | "longitude" | "accuracy">;

/** The location, once (no watching): high accuracy, so one store can be told from the next, and nothing older than
 *  this request, within `timeout` (some browsers count their prompt's time in it). In the iPhone app it's the phone's,
 *  whose own limit starts once it's allowed. Blocked when it's refused, NoLocation when it can't be found. */
async function locate(timeout: number): Promise<Here> {
  if (hasLocationBridge()) {
    const at = await appLocation().catch(() => ({ error: "unavailable" as const }));
    if (!("error" in at)) return at;
    throw at.error === "denied" ? new Blocked("the location was refused") : new NoLocation("no location");
  }
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) { reject(new NoLocation("no location in this browser")); return; }
    navigator.geolocation.getCurrentPosition((p) => resolve(p.coords),
      (e) => reject(e?.code === 1 ? new Blocked("the location was refused") : new NoLocation("no location")),   // 1: PERMISSION_DENIED
      { enableHighAccuracy: true, timeout, maximumAge: 0 });
  });
}

/** The points-of-interest search around `at`, as MapKit JS answers it (a callback, which version 5 has and version 6
 *  still takes; version 6 also returns a promise, followed too). */
function search(mk: MapKit, at: Here): Promise<unknown> {
  return new Promise((resolve, reject) => {
    const s = new mk.PointsOfInterestSearch({ center: new mk.Coordinate(at.latitude, at.longitude), radius: SEARCH_RADIUS_M });
    const out = s.search((error, result) => (error ? reject(error) : resolve(result)));
    if (out && typeof (out as Promise<unknown>).then === "function") (out as Promise<unknown>).then(resolve, reject);
  });
}

/** The places around you. The whole lookup gives up after LOOKUP_MS, counted from the start when the location is already
 *  allowed (`granted`), else from when it's allowed (`status` changing, or the location arriving). Until it's allowed,
 *  the wait for it has a limit of its own, ASK_MS with the prompt included: a prompt nobody answers, or that never came
 *  up, ends too. Giving up before the location is in is a NoLocation, after it a LookupFailed. With the location allowed,
 *  Apple's script loads while it's found; otherwise only once the location is there, so a refusal reaches Apple not at all. */
export async function findPlaces({ granted, status }: { granted: boolean; status?: PermissionStatus | null }): Promise<Found> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  let counting = false, located = false;
  let end = (_: LookupFailed) => {};
  const limit = new Promise<never>((_, reject) => { end = reject; });
  const give = (ms: number) => {
    clearTimeout(timer);
    timer = setTimeout(() => end(located ? new LookupFailed("the lookup took too long") : new NoLocation("no location in time")), ms);
  };
  const startLimit = () => { if (!counting) { counting = true; give(LOOKUP_MS); } };
  const tooMany = (e: TooMany) => end(e);
  refused = tooMany;
  limit.catch(() => { /* raced below; a limit that fires after the lookup ended has no one to tell */ });
  const allowed = () => { if (status?.state === "granted") startLimit(); };
  if (granted) startLimit(); else { give(ASK_MS); status?.addEventListener("change", allowed); }
  const race = <T,>(p: Promise<T>) => Promise.race([p, limit]);
  try {
    let maps = granted ? mapKit() : null;
    maps?.catch(() => { /* awaited below, once the location is in */ });
    const at = await race(locate(granted ? LOCATE_MS : ASK_MS));
    located = true;
    startLimit();
    maps ??= mapKit();
    const mk = await race(maps);
    const reply = await race(search(mk, at));
    return { places: nearest(reply, at), accuracy: at.accuracy };
  } catch (e) {
    throw e instanceof Blocked || e instanceof LookupFailed ? e : new LookupFailed("the search failed");
  } finally {
    clearTimeout(timer);
    if (refused === tooMany) refused = null;
    status?.removeEventListener("change", allowed);
  }
}

/** Forget a loaded MapKit JS (the tests). */
export function forgetMapKit(): void {
  loading = null;
  delete (window as unknown as Record<string, unknown>).mapkit;
}

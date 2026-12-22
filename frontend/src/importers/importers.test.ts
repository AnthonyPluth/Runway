import { afterEach, describe, expect, it, vi } from "vitest";
import amazon from "../../../ios/Runway/StoreEngine/importers/amazon.js?raw";
import carta from "../../../ios/Runway/StoreEngine/importers/carta.js?raw";
import costco from "../../../ios/Runway/StoreEngine/importers/costco.js?raw";
import page from "../../../ios/Runway/StoreEngine/importers/page.js?raw";
import stores from "../../../ios/Runway/StoreEngine/importers/stores.js?raw";
import target from "../../../ios/Runway/StoreEngine/importers/target.js?raw";
import util from "../../../ios/Runway/StoreEngine/importers/util.js?raw";
import { errMsg } from "../lib/act";

const FILES: Record<string, string> = {
  "page.js": page, "util.js": util, "stores.js": stores,
  "amazon.js": amazon, "target.js": target, "costco.js": costco, "carta.js": carta,
};

type Api = { base: string; key: string };
interface Worker {
  signedInAt: (url: unknown) => boolean;
  storeUrl: (url: unknown) => string;
  checkedArgs: (cmd: string, args: unknown[]) => unknown[];
  costcoWindows: (since: string | null, days: number, today?: Date) => [Date, Date][];
  costcoSignedOut: (url: string | null) => boolean;
  costcoDate: (d: Date) => string;
  costcoState: (storage: Record<string, [string, string]>) => { ready: boolean; stale: boolean; missing: string[]; keys: string[] };
  costcoReady: (page: unknown, g: unknown) => Promise<void>;
  cartaLook: () => Look;
  targetHistoryUrl: (tpl: string, api: Api, type: string, page: number, size: number) => string;
  targetUrl: (tpl: string, api: Api, order: string) => string;
  targetApiFromRequests: () => { base: string; key: string; from: string } | null;
  amazonNextPage: (next: Record<string, string>) => [string, { method: string; headers: Record<string, string>; body: string }];
  inParallel: <T>(items: T[], width: number, fn: (item: T) => Promise<void>) => Promise<void>;
  withTimeout: <T>(p: Promise<T>, ms: number, message: string, ErrorType?: new (m: string) => Error) => Promise<T>;
  stopsImport: (e: unknown) => boolean;
  HiddenUnavailable: new (m: string) => Error;
  TARGET_OLD_HISTORY: string;
  requested: (url: string) => void;
}

function load(): Worker {
  let onRequest: (d: { url: string }) => void = () => {};
  // target.js listens to webRequest where there is one (a browser; the iPhone app has none).
  const chrome = { webRequest: { onBeforeRequest: { addListener: (f: typeof onRequest) => { onRequest = f; } } } };
  const body = Object.values(FILES).join("\n") + `
    return { signedInAt, storeUrl, checkedArgs, costcoWindows, costcoSignedOut, costcoDate, costcoState, costcoReady, cartaLook, targetHistoryUrl, targetUrl, targetApiFromRequests,
             amazonNextPage, inParallel, withTimeout, stopsImport, HiddenUnavailable, TARGET_OLD_HISTORY };`;
  const w = new Function("chrome", body)(chrome) as Worker;
  return { ...w, requested: (url) => onRequest({ url }) };
}
const w = load();
const ymd = ([a, b]: [Date, Date]) => [a, b].map((d) => `${d.getFullYear()}-${d.getMonth() + 1}-${d.getDate()}`).join("..");
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

describe("storeUrl", () => {
  it.each([
    "https://www.amazon.com/gp/your-account/order-details?orderID=1",
    "https://www.target.com/orders",
    "https://api.target.com/guest_order_aggregations/v1/order_history?key=abc",
    "https://www.costco.com/myaccount",
    "https://ecom-api.costco.com/ebusiness/order/v1/orders/graphql",
    "https://carta.com/",
    "https://app.carta.com/investors/",
    "https://a.b.carta.com/x",
  ])("allows %s", (url) => {
    expect(w.storeUrl(url)).toBe(new URL(url).href);
  });

  it.each([
    ["not https", "http://www.amazon.com/orders"],
    ["javascript:", "javascript:alert(1)"],
    ["data:", "data:text/html,hi"],
    ["a relative address", "/orders"],
    ["not an address", "not a url"],
    ["an empty string", ""],
    ["a sign-in in the address", "https://user:pw@www.amazon.com/"],
    ["a user name only", "https://user@www.amazon.com/"],
    ["a store's name as a sub-domain of another host", "https://www.amazon.com.evil.example/"],
    ["a store's name in the path", "https://evil.example/www.amazon.com"],
    ["a store's name in the user part", "https://www.amazon.com@evil.example/"],
    ["a look-alike host", "https://www.amazon.com-orders.example/"],
    ["a look-alike without a dot", "https://evilcarta.com/"],
    ["a look-alike of Carta's sub-domains", "https://app.carta.com.evil.example/"],
    ["a host that isn't listed", "https://smile.amazon.com/"],
    ["another Amazon", "https://www.amazon.co.uk/"],
    ["the bare store domain (only www is allowed)", "https://amazon.com/"],
    ["another Target host", "https://redsky.target.com/"],
    ["another Costco host", "https://www.costco.ca/"],
    ["a store's host on another scheme", "wss://www.target.com/"],
    ["an IP address", "https://127.0.0.1/"],
  ])("refuses %s", (_why, url) => {
    expect(() => w.storeUrl(url)).toThrow(/isn't an Amazon, Target, Costco or Carta address/);
  });

  it("names the refused address, cut to 80 characters", () => {
    const long = "http://evil.example/" + "a".repeat(200);
    let message = "";
    try { w.storeUrl(long); } catch (e) { message = errMsg(e); }
    expect(message).toBe(`Runway won't read ${long.slice(0, 80)}: it isn't an Amazon, Target, Costco or Carta address.`);
  });

  it("returns the normalised address", () => {
    expect(w.storeUrl("https://WWW.Target.com/a b")).toBe("https://www.target.com/a%20b");
  });
});

describe("checkedArgs", () => {
  it("checks the address of a command that goes somewhere, and keeps the other arguments", () => {
    for (const cmd of ["fetch", "go", "costcoFetch"]) {
      expect(w.checkedArgs(cmd, ["https://www.target.com/x", { a: 1 }, "z"])).toEqual(["https://www.target.com/x", { a: 1 }, "z"]);
      expect(() => w.checkedArgs(cmd, ["https://evil.example/", {}])).toThrow(/Runway won't read/);
      expect(() => w.checkedArgs(cmd, [])).toThrow(/Runway won't read undefined/);
    }
  });

  it("passes the other commands' arguments through", () => {
    const args = ["not an address"];
    expect(w.checkedArgs("html", args)).toBe(args);
    expect(w.checkedArgs("calls", args)).toBe(args);
  });
});

describe("costcoSignedOut", () => {
  it.each([
    "https://www.costco.com/LogonForm?x=1",
    "https://www.costco.com/LogoffView",
    "https://signin.costco.com/oauth2/authorize",
    "https://www.costco.com/logonform",
  ])("is true for %s", (url) => expect(w.costcoSignedOut(url)).toBe(true));

  it.each([
    "https://www.costco.com/myaccount",
    "https://www.costco.com/orders-and-purchases",
    "",
    null,
  ])("is false for %s", (url) => expect(w.costcoSignedOut(url)).toBe(false));
});

describe("costcoDate", () => {
  it("is month without a leading zero, day with one", () => {
    expect(w.costcoDate(new Date(2025, 8, 1))).toBe("9/01/2025");
    expect(w.costcoDate(new Date(2025, 11, 25))).toBe("12/25/2025");
  });
});

describe("costcoWindows", () => {
  const today = new Date(2025, 8, 10);

  it("covers since..today in stretches of at most `days`, newest first", () => {
    expect(w.costcoWindows("2025-06-01", 90, today).map(ymd)).toEqual(["2025-6-13..2025-9-10", "2025-6-1..2025-6-12"]);
  });

  it("is one window when since is within the stretch, and starts on `since`", () => {
    expect(w.costcoWindows("2025-09-01", 90, today).map(ymd)).toEqual(["2025-9-1..2025-9-10"]);
    expect(w.costcoWindows("2025-09-10", 90, today).map(ymd)).toEqual(["2025-9-10..2025-9-10"]);
  });

  it("has no gaps or overlaps between windows", () => {
    const ws = w.costcoWindows("2024-01-15", 30, today);
    expect(ws.length).toBeGreaterThan(10);
    for (let i = 1; i < ws.length; i++) {
      const [from] = ws[i - 1];
      const dayBefore = new Date(from.getFullYear(), from.getMonth(), from.getDate() - 1);
      expect(ws[i][1]).toEqual(dayBefore);
    }
    expect(ws.at(-1)![0]).toEqual(new Date(2024, 0, 15));
    expect(ws.every(([a, b]) => Math.round((b.getTime() - a.getTime()) / 864e5) <= 29)).toBe(true);
  });

  it("goes back 180 days without a (valid) since", () => {
    for (const since of [null, "", "yesterday", "25-01-01"]) {
      const ws = w.costcoWindows(since, 90, today);
      expect(ws.at(-1)![0]).toEqual(new Date(2025, 8, 10 - 180));
      expect(ws[0][1]).toEqual(today);
    }
  });

  it("reads the date part of a longer timestamp", () => {
    expect(w.costcoWindows("2025-09-05T10:00:00", 90, today).map(ymd)).toEqual(["2025-9-5..2025-9-10"]);
  });

  it("is empty when since is after today", () => {
    expect(w.costcoWindows("2025-09-11", 90, today)).toEqual([]);
  });

  it("stops at 60 windows (fifteen years of 90 days)", () => {
    expect(w.costcoWindows("1990-01-01", 90, today)).toHaveLength(60);
  });

  it("defaults to today's date", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(2025, 8, 10, 15, 30));
    try {
      expect(w.costcoWindows("2025-09-08", 90).map(ymd)).toEqual(["2025-9-8..2025-9-10"]);
    } finally { vi.useRealTimers(); }
  });
});

describe("Target addresses", () => {
  const api = { base: "https://api.target.com/guest_order_aggregations/v1", key: "a b&c" };

  it("targetHistoryUrl fills in a template, encoding the key", () => {
    expect(w.targetHistoryUrl("{base}/h?p={page}&n={size}&t={type}&key={key}", api, "STORE", 3, 100))
      .toBe("https://api.target.com/guest_order_aggregations/v1/h?p=3&n=100&t=STORE&key=a%20b%26c");
  });

  it("targetHistoryUrl builds the older address when Runway doesn't say", () => {
    expect(w.targetHistoryUrl(w.TARGET_OLD_HISTORY, { ...api, key: "k" }, "ONLINE", 1, 10))
      .toBe("https://api.target.com/guest_order_aggregations/v1/order_history?page_number=1&page_size=10" +
        "&order_purchase_type=ONLINE&pending_order=true&shipt_status=true&key=k");
  });

  it("targetUrl fills in an order's address, encoding the number", () => {
    expect(w.targetUrl("{base}/o/{order}?key={key}", api, "12/3 4")).toBe(
      "https://api.target.com/guest_order_aggregations/v1/o/12%2F3%204?key=a%20b%26c");
  });

  it("targetApiFromRequests prefers the newest order-API call with a key, else another call's key", () => {
    expect(w.targetApiFromRequests()).toBeNull();
    w.requested("https://api.target.com/other/v1/thing?key=k1");
    expect(w.targetApiFromRequests()).toEqual({ base: "https://api.target.com/guest_order_aggregations/v1", key: "k1", from: "requests" });
    w.requested("https://api.target.com/x/guest_order_aggregations/v1/order_history?key=k2&page=1");
    w.requested("https://api.target.com/other/v1/thing?key=k3");
    w.requested("https://api.target.com/nokey");
    expect(w.targetApiFromRequests()).toEqual({ base: "https://api.target.com/x/guest_order_aggregations/v1", key: "k2", from: "requests" });
  });
});

describe("amazonNextPage", () => {
  it("posts the older page's form back to the payments page", () => {
    const [url, init] = w.amazonNextPage({ "ppw-widgetState": "s", ie: "UTF-8", "ppw-next": "" });
    expect(url).toBe("https://www.amazon.com/cpe/yourpayments/transactions");
    expect(init.headers["Content-Type"]).toBe("application/x-www-form-urlencoded");
    expect(new URLSearchParams(init.body).get("ppw-widgetState")).toBe("s");
  });

  it("asks the newer page's data address for the transactions after the last key", () => {
    const [url, init] = w.amazonNextPage({ exclusiveStartKey: "k", token: "t", locale: "en-US", widgetName: "ViewTransactions" });
    expect(url).toBe("https://www.amazon.com/payments-portal/data/iris/live/v1/data/manage/get-transactions");
    expect(w.storeUrl(url)).toBe(url);   // an address the importers may read
    expect(init.method).toBe("POST");
    expect(init.headers["x-amzn-upx-token"]).toBe("t");
    expect(JSON.parse(init.body)).toEqual({ type: "GetTransactions", locale: "en-US", exclusiveStartKey: "k", widgetName: "ViewTransactions" });
  });
});

describe("inParallel", () => {
  it("runs fn over every item, at most `width` at a time", async () => {
    let active = 0, peak = 0;
    const seen: number[] = [];
    await w.inParallel([1, 2, 3, 4, 5, 6, 7], 3, async (n) => {
      peak = Math.max(peak, ++active);
      await sleep(5);
      seen.push(n);
      active--;
    });
    expect(peak).toBe(3);
    expect(seen.sort()).toEqual([1, 2, 3, 4, 5, 6, 7]);
  });

  it("does nothing for no items, and never starts more workers than items", async () => {
    const fn = vi.fn(async () => {});
    await w.inParallel([], 4, fn);
    expect(fn).not.toHaveBeenCalled();
    let active = 0, peak = 0;
    await w.inParallel([1, 2], 10, async () => { peak = Math.max(peak, ++active); await sleep(5); active--; });
    expect(peak).toBe(2);
  });

  it("stops taking new items after the first failure, and rejects with it", async () => {
    const started: number[] = [];
    const run = w.inParallel([1, 2, 3, 4, 5, 6], 2, async (n) => {
      started.push(n);
      await sleep(5);
      if (n === 2) throw new Error("boom");
    });
    await expect(run).rejects.toThrow("boom");
    expect(started).toEqual([1, 2, 3]);
  });
});

describe("withTimeout", () => {
  it("passes the promise's value through", async () => {
    await expect(w.withTimeout(Promise.resolve(7), 1000, "late")).resolves.toBe(7);
  });

  it("passes its rejection through", async () => {
    await expect(w.withTimeout(Promise.reject(new Error("no")), 1000, "late")).rejects.toThrow("no");
  });

  it("rejects with the message once the time has passed", async () => {
    vi.useFakeTimers();
    try {
      const result = expect(w.withTimeout(new Promise(() => {}), 500, "stalled")).rejects.toThrow("stalled");
      await vi.advanceTimersByTimeAsync(500);
      await result;
    } finally { vi.useRealTimers(); }
  });

  it("uses the error type it's given", async () => {
    vi.useFakeTimers();
    try {
      const result = expect(w.withTimeout(new Promise(() => {}), 10, "gone", w.HiddenUnavailable))
        .rejects.toBeInstanceOf(w.HiddenUnavailable);
      await vi.advanceTimersByTimeAsync(10);
      await result;
    } finally { vi.useRealTimers(); }
  });

  it("clears its timer once the promise settles", async () => {
    vi.useFakeTimers();
    try {
      await w.withTimeout(Promise.resolve(1), 1000, "late");
      expect(vi.getTimerCount()).toBe(0);
    } finally { vi.useRealTimers(); }
  });
});

describe("stopsImport", () => {
  it("is true for the errors that end a store's import", () => {
    expect(w.stopsImport(new w.HiddenUnavailable("x"))).toBe(true);
    expect(w.stopsImport(Object.assign(new Error("x"), { signin: true }))).toBe(true);
    expect(w.stopsImport(Object.assign(new Error("x"), { limited: true }))).toBe(true);
    expect(w.stopsImport({ code: "signin" })).toBe(true);
    expect(w.stopsImport({ code: "robot" })).toBe(true);
  });

  it("is false for an error that only skips one order", () => {
    expect(w.stopsImport(new Error("x"))).toBe(false);
    expect(w.stopsImport({ code: "other" })).toBe(false);
    expect(w.stopsImport(null)).toBe(false);
    expect(w.stopsImport(undefined)).toBe(false);
  });
});

const AMAZON_SIGNIN = "https://www.amazon.com/ap/signin?openid.return_to=x";
const AMAZON_PAYMENTS = "https://www.amazon.com/cpe/yourpayments/transactions";

describe("signedInAt", () => {
  it.each([
    AMAZON_PAYMENTS,
    "https://www.amazon.com/gp/your-account/order-details?orderID=1",
    "https://www.target.com/orders",
    "https://www.costco.com/myaccount/#/app/orders",
    "https://app.carta.com/investors/individual/1/portfolio/",
  ])("is true past the sign-in: %s", (url) => {
    expect(w.signedInAt(url)).toBe(true);
  });

  it.each([
    ["Amazon's sign-in", AMAZON_SIGNIN],
    ["Amazon's two-step", "https://www.amazon.com/ap/mfa?arb=1"],
    ["Amazon's account claim", "https://www.amazon.com/ax/claim/intent"],
    ["Amazon's robot check", "https://www.amazon.com/errors/validateCaptcha"],
    ["Target's sign-in", "https://www.target.com/login?client_id=x"],
    ["Costco's sign-in form", "https://www.costco.com/LogonForm"],
    ["Costco's sign-in host (one the app can't see)", "https://signin.costco.com/x"],
    ["Carta's sign-in", "https://app.carta.com/accounts/login/"],
    ["not a store", "https://evil.example/orders"],
    ["no address (a page the app may not see)", undefined],
  ])("is false on %s", (_why, url) => {
    expect(w.signedInAt(url)).toBe(false);
  });
});

describe("costcoState", () => {
  const STORAGE: Record<string, [string, string]> = { a: ["idToken", "Bearer "], c: ["clientID", ""] };
  const jwt = (exp: number) => `h.${btoa(JSON.stringify({ exp })).replace(/=/g, "")}.s`;
  const store = (items: Record<string, string>) => {
    vi.stubGlobal("localStorage", Object.assign(Object.create({ getItem: (k: string) => items[k] ?? null }), items));
    vi.stubGlobal("document", { querySelectorAll: () => [] });
    vi.stubGlobal("location", { href: "https://www.costco.com/myaccount/" });
  };
  afterEach(() => vi.unstubAllGlobals());

  it("is ready with the keys under their own names and a token that lasts", () => {
    store({ idToken: jwt(Date.now() / 1000 + 900), clientID: "x" });
    expect(w.costcoState(STORAGE)).toMatchObject({ ready: true, stale: false, missing: [] });
  });

  it("finds a key written in other letters or punctuation", () => {
    store({ id_token: jwt(Date.now() / 1000 + 900), CLIENTID: "x" });
    expect(w.costcoState(STORAGE)).toMatchObject({ ready: true, missing: [] });
  });

  it("prefers the exact key when two names differ only in punctuation", () => {
    store({ id_token: "not-a-token", idToken: jwt(Date.now() / 1000 + 900), clientID: "x" });
    expect(w.costcoState(STORAGE)).toMatchObject({ ready: true, stale: false });
  });

  it("is stale when the token is about to run out", () => {
    store({ idToken: jwt(Date.now() / 1000 + 30), clientID: "x" });
    expect(w.costcoState(STORAGE)).toMatchObject({ ready: false, stale: true });
  });

  it("names what's missing, and lists only sign-in-like keys with long numbers blanked", () => {
    store({ clientID: "x", authToken123456: "v", cartItems: "v", email_a_b: "v" });
    const s = w.costcoState(STORAGE);
    expect(s).toMatchObject({ ready: false, stale: false, missing: ["idToken"] });
    expect(s.keys).toContain("authToken#");
    expect(s.keys).not.toContain("cartItems");
    expect(JSON.stringify(s)).not.toContain("123456");
  });
});

describe("costcoReady", () => {
  afterEach(() => vi.useRealTimers());

  it("says which keys are missing, by name only", async () => {
    vi.useFakeTimers();
    const state = { ready: false, stale: false, missing: ["idToken"], keys: ["authToken#"], url: "https://www.costco.com/myaccount/" };
    const page = { hidden: false, url: state.url, run: async () => state };
    const done = w.costcoReady(page, { storage_headers: {}, page: state.url }).catch((e: Error) => e);
    await vi.advanceTimersByTimeAsync(30000);
    const e = (await done) as Error;
    expect(e.message).toMatch(/Couldn't find how costco\.com signs its order requests/);
    expect(e.message).toContain("Missing in the page's storage: idToken.");
    expect(e.message).toContain("Sign-in-like keys it does keep: authToken#.");
  });
});

// What Carta's page has, for the importer to look at: made-up, like every reply here.
interface CartaPage { embedded?: unknown[]; used?: string[]; links?: string[]; lands?: string }
interface Look { url: string; used: string[]; embedded: string[]; links: string[]; signedOut: boolean }
const APP = "https://app.carta.com";

// importCarta over a fake web view, with Runway's answers: the pages it opened, what it sent, the addresses it read, and how it
// ended (its result or its error, and what it finished with).
async function readCarta(pages: Record<string, CartaPage>, replies: Record<string, unknown>, answers: Record<string, { follow?: string[]; open?: string[] }>, failToOpen: string[] = []) {
  const opened: string[] = [], fetched: string[] = [], sent: { url: string; data: unknown }[] = [], calls: string[] = [], finished: unknown[] = [];
  let at = "";
  const go = (url: string) => { opened.push(url); at = url; };
  const here = () => pages[at] ?? {};
  const page = {
    navigate: async (url: string) => {
      const target = w.storeUrl(url);
      opened.push(target);
      if (failToOpen.includes(target)) throw new Error("The page didn't load.");
      at = target;
    },
    close: async () => { calls.push("close"); },
    run: async (cmd: string, url: string) => {
      if (cmd === "look") {
        const { embedded = [], used = [], links = [], lands } = here();
        return { url: lands ?? at, used, links, embedded: embedded.map((e) => JSON.stringify(e)), signedOut: false } satisfies Look;
      }
      fetched.push(url);
      return { ok: url in replies, status: url in replies ? 200 : 404, url, text: url in replies ? JSON.stringify(replies[url]) : "" };
    },
  };
  const runway = async (path: string, body: { url: string; data: unknown } & Record<string, unknown>) => {
    calls.push(path);
    if (path === "/api/ext/carta/start") return { start_url: `${APP}/`, max_follow: 60 };
    if (path === "/api/ext/carta/finish") { finished.push(body); return { companies: 1, grants: 2, pages: 3 }; }
    sent.push(body);
    return answers[body.url] ?? { follow: [] };
  };
  const now = (f: () => void) => { f(); return 0; };
  const importCarta = new Function("runway", "setTimeout", "clearTimeout", Object.values(FILES).join("\n") + "\nreturn importCarta;")(
    runway, now, () => {}) as (progress: (line: string) => void, Page: unknown) => Promise<unknown>;
  let result: unknown, error: unknown;
  try { result = await importCarta(() => {}, { open: async (url: string) => { go(url); return page; } }); } catch (e) { error = e; }
  return { result, error, finished, opened, fetched, sent, calls, reported: sent.filter((s) => JSON.stringify(s.data) === '{"page":true}').map((s) => s.url) };
}

describe("importCarta", () => {
  const HOME = `${APP}/home/`, SWITCHER = `${APP}/api/fe-platform/account-switcher/`;
  const ACCOUNT = `${APP}/api/profiles/landing-page-redirect/o/5550002/`, PORTFOLIO = `${APP}/investors/individual/5550001/portfolio/`;
  const COMPANIES = `${APP}/api/investors/portfolio/fund/5550001/list/`;
  const accounts = { accounts: [{ name: "Pat Doe's Portfolio", accountType: "portfolio", url: "/api/profiles/landing-page-redirect/o/5550002/" }] };

  it("opens the account Runway names, and reads the page it lands on", async () => {
    const r = await readCarta({
      [`${APP}/`]: { lands: HOME, embedded: [{ home: 1 }], used: [SWITCHER],
                     links: ["https://carta.com/equity-management/", "https://www.carta.com/lp-portfolio-analytics/", `${APP}/equity/help/`] },
      [ACCOUNT]: { lands: PORTFOLIO, embedded: [{ corporation_pk: 5550001 }], links: ["https://carta.com/portfolio/", `${PORTFOLIO}#top`] },
    }, { [SWITCHER]: accounts, [COMPANIES]: { results: { companies: [] } } }, {
      [SWITCHER]: { follow: [], open: [ACCOUNT] },
      [PORTFOLIO]: { follow: [COMPANIES], open: [] },
    });
    expect(r.opened).toEqual([`${APP}/`, ACCOUNT, `${APP}/equity/help/`]);   // the account before the page's own links
    expect(r.reported).toEqual([HOME, PORTFOLIO, `${APP}/equity/help/`]);   // where each ended up, after Carta's redirects
    expect(r.sent).toContainEqual({ url: SWITCHER, data: accounts });
    expect(r.sent).toContainEqual({ url: `${PORTFOLIO}#embedded-0`, data: { corporation_pk: 5550001 } });
    expect(r.sent).toContainEqual({ url: COMPANIES, data: { results: { companies: [] } } });
    expect(r.calls.slice(-2)).toEqual(["close", "/api/ext/carta/finish"]);
    expect(r.finished).toEqual([{}]);   // every page opened: nothing to add
    expect(r.error).toBeUndefined();
    expect(r.result).toEqual({ companies: 1, grants: 2, pages: 3 });
  });

  it("opens nothing off app.carta.com, whoever names it, and never one to stay away from", async () => {
    const r = await readCarta({ [`${APP}/`]: { lands: HOME, embedded: [{}], links: ["http://app.carta.com/portfolio/"] } }, {}, {
      [`${HOME}#embedded-0`]: { open: ["https://evil.example/portfolio/", "https://carta.com/portfolio/", "javascript:alert(1)", `${APP}/logout/`, ACCOUNT] },
    });
    expect(r.opened).toEqual([`${APP}/`, ACCOUNT]);
  });

  it("reads nothing on a page Carta sends elsewhere, and still says where it ended up", async () => {
    const marketing = "https://carta.com/equity-management/";
    const r = await readCarta({
      [`${APP}/`]: { lands: HOME, embedded: [{}] },
      [ACCOUNT]: { lands: marketing, embedded: [{ tracking: 1 }], used: ["https://carta.com/api/portfolio/"], links: [`${APP}/portfolio/`] },
    }, {}, { [`${HOME}#embedded-0`]: { open: [ACCOUNT] } });
    expect(r.reported).toEqual([HOME, marketing]);
    expect(r.sent.map((s) => s.url)).toEqual([HOME, `${HOME}#embedded-0`, marketing]);
    expect(r.fetched).toEqual([]);
    expect(r.opened).toEqual([`${APP}/`, ACCOUNT]);
  });

  // Runway keeps what was read, and the import still fails, so the app doesn't count it as a full one (a success would hide
  // that the skipped portfolio's holdings are old, and put off the next import).
  it.each([
    ["a page", 1, [ACCOUNT]],
    ["two pages", 2, [ACCOUNT, `${APP}/investors/individual/5550004/portfolio/`]],
  ])("skips %s that won't load, reads and saves the rest, then says so", async (_, skipped, wontLoad) => {
    const SECOND = `${APP}/investors/individual/5550003/portfolio/`;
    const r = await readCarta({
      [`${APP}/`]: { lands: HOME, embedded: [{}] },
      [SECOND]: { lands: SECOND, embedded: [{ corporation_pk: 5550003 }] },
    }, {}, { [`${HOME}#embedded-0`]: { open: [...wontLoad, SECOND] } }, wontLoad);
    expect(r.opened).toEqual([`${APP}/`, ...wontLoad, SECOND]);
    expect(r.reported).toEqual([HOME, SECOND]);
    expect(r.sent).toContainEqual({ url: `${SECOND}#embedded-0`, data: { corporation_pk: 5550003 } });
    expect(r.calls.slice(-2)).toEqual(["close", "/api/ext/carta/finish"]);
    expect(r.finished).toEqual([{ skipped }]);
    expect(r.result).toBeUndefined();
    expect(r.error).toEqual(new Error(`Carta: ${skipped} of its pages wouldn't open, so some holdings may be out of date. Runway will try again.`));
  });

  it("visits twelve pages at most, the ones Runway named included", async () => {
    const links = Array.from({ length: 20 }, (_, i) => `${APP}/portfolio/${i + 1}/`);
    const r = await readCarta({ [`${APP}/`]: { lands: HOME, embedded: [{}], links } }, {}, { [`${HOME}#embedded-0`]: { open: [ACCOUNT] } });
    expect(r.opened).toEqual([`${APP}/`, ACCOUNT, ...links.slice(0, 10)]);
    expect(r.reported).toHaveLength(12);
  });
});

describe("cartaLook", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("lists only app.carta.com's links, and the data addresses the page used on Carta's own hosts", () => {
    const links = [`${APP}/portfolio/`, "/holdings/", "https://carta.com/equity-management/", "https://support.carta.com/s/equity/", "https://evil.example/portfolio/"];
    vi.stubGlobal("location", { href: `${APP}/home/`, pathname: "/home/" });
    vi.stubGlobal("document", { querySelectorAll: (q: string) => (q === "a[href]" ? links.map((href) => ({ href: new URL(href, `${APP}/home/`).href })) : []) });
    vi.stubGlobal("performance", { getEntriesByType: () => [
      { initiatorType: "fetch", name: `${APP}/api/me/` }, { initiatorType: "xmlhttprequest", name: "https://api.carta.com/v1/me/" },
      { initiatorType: "script", name: `${APP}/app.js` }, { initiatorType: "fetch", name: "https://evil.example/track" },
    ] });
    expect(w.cartaLook()).toEqual({ url: `${APP}/home/`, used: [`${APP}/api/me/`, "https://api.carta.com/v1/me/"], embedded: [],
                                    links: [`${APP}/portfolio/`, `${APP}/holdings/`], signedOut: false });
  });
});

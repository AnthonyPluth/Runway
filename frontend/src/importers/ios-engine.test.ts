// The iPhone app runs the store importers (ios/Runway/StoreEngine/importers/) in a page of its own, with engine.js giving them
// runway(), store and AppPage. These run the same files here, with the app faked.
import { describe, expect, it } from "vitest";
import amazon from "../../../ios/Runway/StoreEngine/importers/amazon.js?raw";
import carta from "../../../ios/Runway/StoreEngine/importers/carta.js?raw";
import costco from "../../../ios/Runway/StoreEngine/importers/costco.js?raw";
import stores from "../../../ios/Runway/StoreEngine/importers/stores.js?raw";
import target from "../../../ios/Runway/StoreEngine/importers/target.js?raw";
import util from "../../../ios/Runway/StoreEngine/importers/util.js?raw";
import engineHtml from "../../../ios/Runway/StoreEngine/engine.html?raw";
import engine from "../../../ios/Runway/StoreEngine/engine.js?raw";
import cases from "../../../ios/Tests/StoreURLCases.json";

// In the order engine.html loads them.
const FILES: Record<string, string> = {
  "importers/util.js": util, "importers/stores.js": stores, "importers/amazon.js": amazon, "importers/target.js": target,
  "importers/costco.js": costco, "importers/carta.js": carta, "engine.js": engine,
};

type Msg = Record<string, unknown> & { op: string };
type Reply = (msg: Msg) => unknown;
interface Engine {
  runImport: (retailer: string) => Promise<{ ok: boolean; needsSignIn?: boolean; message: string }>;
  runway: (path: string, body?: unknown) => Promise<unknown>;
  AppPage: { open: (url: string) => Promise<unknown> };
  storeUrl: (url: unknown) => string;
  signedInAt: (url: unknown) => boolean;
  summary: (r: Record<string, number>) => string;
}

// The engine page with no `chrome` (as in the app), timers that fire at once, and the app's message handler faked by `reply`.
function load(reply: Reply) {
  const sent: Msg[] = [];
  const win: Record<string, unknown> = {
    webkit: { messageHandlers: { runwayEngine: { postMessage: async (msg: Msg) => {
      const copy = structuredClone(msg);
      sent.push(copy);
      return structuredClone(reply(copy));
    } } } },
  };
  const now = (f: () => void) => { f(); return 0; };
  const body = Object.values(FILES).join("\n") + "\nreturn { runImport, runway, AppPage, storeUrl, signedInAt, summary };";
  const e = new Function("window", "setTimeout", "clearTimeout", body)(win, now, () => {}) as Engine;
  return { e, sent, win };
}

describe("the engine page", () => {
  it("loads the importers and engine.js, in the order the tests do", () => {
    const srcs = [...engineHtml.matchAll(/<script src="([^"]+)">/g)].map((m) => m[1]);
    expect(srcs).toEqual(Object.keys(FILES));
  });

  it("allows no network of its own (its CSP)", () => {
    expect(engineHtml).toContain(`content="default-src 'none'; script-src runway-engine:; base-uri 'none'; form-action 'none'"`);
  });

  it("runs the importers without a chrome object", () => {
    const { e, win } = load(() => ({}));
    expect(typeof e.runImport).toBe("function");
    expect(Object.isFrozen(win.runwayEngine)).toBe(true);
  });

  it("shows the Stores card's summary line", () => {
    const { e } = load(() => ({}));
    expect(e.summary({ orders: 12, matched: 3, unmatched: 1 })).toBe("12 orders · 3 newly matched · 1 not matched yet");
    expect(e.summary({ grants: 2, companies: 1, pages: 4 })).toBe("1 company · 2 grants");
  });
});

describe("the app and the importers check addresses alike", () => {
  const { e } = load(() => ({}));
  it.each(cases.storeUrl.allowed)("storeUrl allows %s", (url) => { expect(() => e.storeUrl(url)).not.toThrow(); });
  it.each(cases.storeUrl.refused)("storeUrl refuses %s", (url) => { expect(() => e.storeUrl(url)).toThrow(/Runway won't read/); });
  it.each(cases.signedInAt.signedIn)("signedInAt is true on %s", (url) => { expect(e.signedInAt(url)).toBe(true); });
  it.each(cases.signedInAt.notSignedIn)("signedInAt is false on %s", (url) => { expect(e.signedInAt(url)).toBe(false); });
});

describe("runway()", () => {
  it("asks the app to post to Runway, and answers with Runway's reply", async () => {
    const { e, sent } = load(() => ({ status: 200, data: { ok: true } }));
    expect(await e.runway("/api/ext/start", { retailer: "amazon" })).toEqual({ ok: true });
    expect(sent).toEqual([{ op: "runway", path: "/api/ext/start", body: { retailer: "amazon" } }]);
  });

  it("throws Runway's error and code, as the importers expect", async () => {
    const { e } = load(() => ({ status: 409, data: { error: "Not yet.", code: "busy" } }));
    await expect(e.runway("/api/ext/start", {})).rejects.toMatchObject({ message: "Not yet.", code: "busy" });
    const { e: e2 } = load(() => ({ status: 302, data: {} }));
    await expect(e2.runway("/api/ext/start", {})).rejects.toThrow("Runway answered 302.");
  });

  it("says what a refused token means: sign in again, or a Runway that doesn't take the app yet", async () => {
    const { e } = load(() => ({ status: 401, data: { error: "Sign in to Runway again.", login: "/auth/login" } }));
    await expect(e.runway("/api/ext/start", {})).rejects.toThrow("Sign in to Runway again.");
    // An older Runway's own words, as it still answers them; the app only recognizes the refusal.
    // eslint-disable-next-line no-restricted-syntax -- quotes what an older Runway says, not what this one tells people
    const { e: old } = load(() => ({ status: 401, data: { error: "Runway doesn't know this key. Make a new one under Settings → Accounts." } }));
    await expect(old.runway("/api/ext/start", {})).rejects.toThrow("This Runway doesn't take store imports from the app yet. Update Runway, then import again.");
  });

  it("calls nothing but /api/ext/", async () => {
    const { e, sent } = load(() => ({ status: 200, data: {} }));
    for (const path of ["/api/state", "https://evil.example/api/ext/start", "//evil.example/api/ext/x", "api/ext/start"]) {
      await expect(e.runway(path, {})).rejects.toThrow("Runway won't call that address.");
    }
    expect(sent).toEqual([]);
  });
});

describe("AppPage", () => {
  it("never asks the app to open an address storeUrl refuses", async () => {
    const { e, sent } = load(() => ({ page: 1, url: "" }));
    await expect(e.AppPage.open("https://evil.example/")).rejects.toThrow(/Runway won't read/);
    await expect(e.AppPage.open("javascript:alert(1)")).rejects.toThrow(/Runway won't read/);
    expect(sent).toEqual([]);
  });
});

// A whole import, with Runway and the store's page faked through the app's handler.
describe("runImport", () => {
  it("reads Carta, following only Carta's own addresses", async () => {
    const { e, sent } = load((m) => {
      if (m.op === "runway" && m.path === "/api/ext/carta/start") return { status: 200, data: { start_url: "https://app.carta.com/portfolio/", max_follow: 10 } };
      if (m.op === "runway" && m.path === "/api/ext/carta/data") return { status: 200, data: { follow: ["https://evil.example/steal", "https://app.carta.com/api/grants"] } };
      if (m.op === "runway" && m.path === "/api/ext/carta/finish") return { status: 200, data: { grants: 3, companies: 2, pages: 2 } };
      if (m.op === "open") return { page: 7, url: "https://app.carta.com/portfolio/" };
      if (m.op === "run" && m.cmd === "look") {
        return { url: "https://app.carta.com/portfolio/", result: { url: "https://app.carta.com/portfolio/", used: ["https://app.carta.com/api/holdings"], embedded: [], links: [], signedOut: false } };
      }
      if (m.op === "run" && m.cmd === "fetch") return { url: "https://app.carta.com/portfolio/", result: { ok: true, status: 200, text: "{\"x\":1}" } };
      return {};
    });
    expect(await e.runImport("carta")).toEqual({ ok: true, message: "2 companies · 3 grants" });
    const fetched = sent.filter((m) => m.op === "run" && m.cmd === "fetch").map((m) => (m.args as string[])[0]);
    expect(fetched).toEqual(["https://app.carta.com/api/holdings", "https://app.carta.com/api/grants"]);
    expect(JSON.stringify(sent)).not.toContain("evil.example");
    expect(sent.some((m) => m.op === "progress")).toBe(true);
    expect(sent).toContainEqual({ op: "close", page: 7 });
  });

  it("stops at a store's sign-in and keeps the page for the person to sign in on", async () => {
    const { e, sent } = load((m) => {
      if (m.op === "runway") return { status: 200, data: {} };
      if (m.op === "open") return { page: 1, url: "https://www.amazon.com/ap/signin?openid.return_to=x" };
      return {};
    });
    expect(await e.runImport("amazon")).toEqual({ ok: false, needsSignIn: true, message: "Sign in to Amazon to carry on." });
    expect(sent.map((m) => m.op)).toEqual(["runway", "progress", "open", "signIn", "close"]);
    expect(sent.find((m) => m.op === "signIn")).toEqual({ op: "signIn", page: 1, robot: false });
  });

  it("says when Runway can't be reached, without a sign-in", async () => {
    const { e } = load(() => { throw new Error("Couldn't reach Runway (offline)."); });
    expect(await e.runImport("target")).toEqual({ ok: false, needsSignIn: false, message: "Couldn't reach Runway (offline)." });
  });

  it("refuses a store it doesn't know", async () => {
    const { e, sent } = load(() => ({}));
    expect(await e.runImport("walmart")).toEqual({ ok: false, message: "Not a store Runway reads." });
    expect(sent).toEqual([]);
  });

  it("keeps Target's values through the app", async () => {
    const kept: Record<string, unknown> = {};
    const { e, sent } = load((m) => {
      if (m.op === "storeGet") return Object.fromEntries((m.keys as string[]).filter((k) => k in kept).map((k) => [k, kept[k]]));
      if (m.op === "storeSet") { Object.assign(kept, m.values); return {}; }
      if (m.op === "runway" && m.path === "/api/ext/target/history") return { status: 200, data: { orders: [], more: false } };
      if (m.op === "runway" && m.path === "/api/ext/finish") return { status: 200, data: { orders: 0 } };
      if (m.op === "runway") return { status: 200, data: {} };
      if (m.op === "open") return { page: 2, url: "https://www.target.com/orders" };
      if (m.op === "run" && m.cmd === "discover") {
        return { url: "https://www.target.com/orders", result: { base: "https://api.target.com/guest_order_aggregations/v1", key: "k1", from: "page", token: null } };
      }
      if (m.op === "run" && m.cmd === "fetch") return { url: "https://www.target.com/orders", result: { ok: true, status: 200, text: "{}" } };
      return {};
    });
    expect(await e.runImport("target")).toEqual({ ok: true, message: "0 orders" });
    expect(kept.targetApi).toEqual({ base: "https://api.target.com/guest_order_aggregations/v1", key: "k1" });
    expect(sent.some((m) => m.op === "storeGet")).toBe(true);
  });
});

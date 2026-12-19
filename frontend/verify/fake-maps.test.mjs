import { describe, expect, it } from "vitest";
import { FAKE_SPOT, MAPKIT_STAND_IN, MAPKIT_URL, REPLIES, SEARCH_URL, tokenProblem } from "./fake-maps.mjs";

// A token as Runway signs one (runway/domain/storelookup.py), with a made-up signature: the stand-in reads the claims only.
const part = (o) => Buffer.from(JSON.stringify(o)).toString("base64url");
const ORIGIN = "http://127.0.0.1:8765";
const token = (claims = {}, header = {}) => [part({ alg: "ES256", kid: "F6G7H8I9J0", typ: "JWT", ...header }),
  part({ iss: "A1B2C3D4E5", iat: 1000, exp: 1300, scope: "mapkit_js", origin: ORIGIN, ...claims }), "made-up-signature"].join(".");

describe("the store lookup's stand-ins", () => {
  it("take a token MapKit JS would take for this page", () => {
    expect(tokenProblem(token(), ORIGIN)).toBeNull();
  });

  it("refuse a token for another origin, scope or lifetime, or one that isn't ES256 with a key id", () => {
    expect(tokenProblem(token(), "http://127.0.0.1:9999")).toMatch(/not this page's origin/);
    expect(tokenProblem(token({ origin: undefined }), ORIGIN)).toMatch(/not this page's origin/);
    expect(tokenProblem(token({ scope: "maps" }), ORIGIN)).toMatch(/not mapkit_js/);
    expect(tokenProblem(token({ exp: 4600 }), ORIGIN)).toMatch(/not 5 minutes/);
    expect(tokenProblem(token({ iss: "" }), ORIGIN)).toMatch(/no issuer/);
    expect(tokenProblem(token({}, { alg: "HS256" }), ORIGIN)).toMatch(/ES256/);
    expect(tokenProblem(token({}, { kid: undefined }), ORIGIN)).toMatch(/key id/);
    expect(tokenProblem("", ORIGIN)).toBe("no token");
    expect(tokenProblem(null, ORIGIN)).toBe("no token");
    expect(tokenProblem("a.b.c", ORIGIN)).toMatch(/isn't a JWT/);
  });

  it("stand in for Apple's own addresses only, with made-up places in the sea off Null Island", () => {
    expect(MAPKIT_URL).toBe("https://cdn.apple-mapkit.com/mk/x/mapkit.core.js");
    expect(new URL(SEARCH_URL).hostname).toMatch(/\.apple-mapkit\.com$/);
    expect(Math.abs(FAKE_SPOT.latitude) < 0.1 && Math.abs(FAKE_SPOT.longitude) < 0.1).toBe(true);
    expect(REPLIES[0].places).toEqual([]);
    expect(REPLIES[1].places.map((p) => p.name)).toEqual(["Fresh Fields Market", "Corner Cafe", "Main St Fuel"]);
    expect(MAPKIT_STAND_IN).toContain(SEARCH_URL);
    expect(() => new Function(MAPKIT_STAND_IN)).not.toThrow();   // a script that parses
  });
});

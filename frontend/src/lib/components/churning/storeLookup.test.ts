import { describe, expect, it } from "vitest";
import { clearlyNearest, LookupFailed, metres, nearest } from "./storeLookup";

// A made-up spot in the sea a little off Null Island (0°, 0°), and made-up places some metres north of it.
const AT = { latitude: 0.0123, longitude: 0.0456 };
const north = (m: number) => ({ latitude: AT.latitude + m / 111195, longitude: AT.longitude });
const place = (name: string, m: number, kind: string | null = "Store") => ({ name, pointOfInterestCategory: kind, coordinate: north(m) });

describe("nearest", () => {
  it("lists the places nearest first, at most five, with the distance worked out from each one's coordinate", () => {
    const reply = { places: [place("F", 60), place("A", 5), place("C", 20), place("E", 40), place("B", 10), place("D", 30)] };
    const got = nearest(reply, AT);
    expect(got.map((p) => p.name)).toEqual(["A", "B", "C", "D", "E"]);
    expect(got[0].distance).toBeCloseTo(5, 0);
    expect(got[0].kind).toBe("Store");
  });

  it("lists a name once (the nearest), and leaves out a place without a name or a coordinate", () => {
    const reply = { places: [place("Corner Cafe", 30), place("corner cafe ", 12), { name: "No coordinate" }, place("", 1),
      { name: "Bad", coordinate: { latitude: Number.NaN, longitude: 0 } }, null, place("Kindless", 50, null)] };
    expect(nearest(reply, AT).map((p) => [p.name, p.kind])).toEqual([["corner cafe", "Store"], ["Kindless", null]]);
  });

  it("refuses a reply that isn't a search's (no list of places)", () => {
    for (const reply of [null, undefined, {}, { places: "nearby" }, "places", 3]) expect(() => nearest(reply, AT)).toThrow(LookupFailed);
    expect(nearest({ places: [] }, AT)).toEqual([]);
  });
});

describe("clearlyNearest", () => {
  const found = (accuracy: number, ...distances: number[]) => ({ accuracy, places: distances.map((distance, i) => ({ name: `P${i}`, kind: null, distance })) });

  it("is one store only with a location good to 50 m and the nearest under half as far as the next", () => {
    expect(clearlyNearest(found(10, 10, 60))).toBe(true);
    expect(clearlyNearest(found(50, 10, 21))).toBe(true);
    expect(clearlyNearest(found(10, 10, 20))).toBe(false);   // exactly half: not under it
    expect(clearlyNearest(found(51, 10, 60))).toBe(false);
    expect(clearlyNearest(found(10, 40))).toBe(true);        // the only place
    expect(clearlyNearest(found(10))).toBe(false);
  });
});

describe("metres", () => {
  it("measures along the earth", () => {
    expect(metres(AT, north(100))).toBeCloseTo(100, 0);
    expect(metres({ latitude: 0, longitude: 0 }, { latitude: 0, longitude: 1 })).toBeCloseTo(111195, -2);
  });
});

// The iPhone app's location, asked for over the native bridge its shell provides (ios/Runway/LocationBridge.swift):
// `window.webkit.messageHandlers.runwayLocation.postMessage(msg)` answers with a Promise (and rejects with an Error when
// the phone refuses or fails). `status` never shows a prompt; `locate` shows iOS's the first time. While that prompt is
// up nothing is answered, so whoever asks sets the limit. Outside that app there is no bridge.

export type LocationState = "granted" | "prompt" | "denied";
export interface AppLocation { latitude: number; longitude: number; accuracy: number }
export interface NoAppLocation { error: "denied" | "unavailable" }

type Handler = { postMessage(msg: { op: "status" | "locate" }): Promise<unknown> };

const handler = (): Handler | undefined => (globalThis as { webkit?: { messageHandlers?: { runwayLocation?: Handler } } }).webkit?.messageHandlers?.runwayLocation;

/** Whether the page runs inside an iPhone app that can give the location (the bridge is there). */
export const hasLocationBridge = (): boolean => !!handler();

const isObj = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null;
const within = (v: unknown, least: number, most: number): v is number => typeof v === "number" && Number.isFinite(v) && v >= least && v <= most;

/** A `status` reply, checked: null when it isn't the shape the bridge promises. */
export function parseLocationState(v: unknown): LocationState | null {
  const state = isObj(v) ? v.state : null;
  return state === "granted" || state === "prompt" || state === "denied" ? state : null;
}

/** A `locate` reply, checked: null when it isn't the shape the bridge promises. */
export function parseAppLocation(v: unknown): AppLocation | NoAppLocation | null {
  if (!isObj(v)) return null;
  if (v.error !== undefined) return v.error === "denied" || v.error === "unavailable" ? { error: v.error } : null;
  if (!within(v.latitude, -90, 90) || !within(v.longitude, -180, 180) || !within(v.accuracy, 0, Number.MAX_VALUE)) return null;
  return { latitude: v.latitude, longitude: v.longitude, accuracy: v.accuracy };
}

async function call<T>(op: "status" | "locate", parse: (v: unknown) => T | null): Promise<T> {
  const h = handler();
  if (!h) throw new Error("The location bridge is only in the iPhone app");
  const out = parse(await h.postMessage({ op }));
  if (!out) throw new Error("The app sent a reply Runway couldn't read");
  return out;
}

export const appLocationState = () => call("status", parseLocationState);
export const appLocation = () => call("locate", parseAppLocation);

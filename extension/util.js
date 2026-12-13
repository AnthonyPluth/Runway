// Small helpers every part of the background worker uses. Loaded by background.js (importScripts in Chrome, the manifest's
// scripts list in Firefox), like the other files here: classic scripts that share one global scope. The iPhone app runs this
// file and the importers too (ios/Runway/StoreEngine/), so nothing here may touch `chrome`.
/* exported MAX_PAGES, PAUSE_MS, sleep, withTimeout, inParallel, HiddenUnavailable, stopsImport, summary */

const MAX_PAGES = 60;
const PAUSE_MS = 400;        // between order pages, to go at a person's pace rather than hammer the store



const sleep = (ms) => new Promise((r) => setTimeout(r, ms));



// The promise, or an error once `ms` have passed without it settling (so a stalled page can't hold an import forever).
function withTimeout(promise, ms, message, ErrorType = Error) {
  let timer;
  const late = new Promise((_, reject) => { timer = setTimeout(() => reject(new ErrorType(message)), ms); });
  return Promise.race([promise, late]).finally(() => clearTimeout(timer));
}



// Runs fn over items, `width` at a time; the first failure stops it.
async function inParallel(items, width, fn) {
  let next = 0, failed = false;
  await Promise.all(Array.from({ length: Math.min(width, items.length) }, async () => {
    try {
      while (next < items.length && !failed) await fn(items[next++]);
    } catch (e) {
      failed = true;
      throw e;
    }
  }));
}



// The extension's hidden frame giving out: the import starts again in a tab. (Never thrown in the iPhone app.)
class HiddenUnavailable extends Error {}

// Errors that end a store's import rather than skipping one order: signed out, a robot check, the store refusing
// more reads for now, or the hidden page giving out (the import starts again in a tab).
const stopsImport = (e) => e instanceof HiddenUnavailable || !!(e && (e.signin || e.limited || e.code === "signin" || e.code === "robot"));



// The one line a store's result shows (the popup, and the iPhone app's Stores card), from what Runway's finish answered.
function summary(r) {
  if (r.grants !== undefined) return r.grants ? `${r.companies} compan${r.companies === 1 ? "y" : "ies"} · ${r.grants} grant${r.grants === 1 ? "" : "s"}`
    : `No grants found in ${r.pages} replies (see Runway's Settings)`;
  const bits = [`${r.orders} orders`];
  if (r.matched) bits.push(`${r.matched} newly matched`);
  if (r.split) bits.push(`${r.split} split`);
  if (r.category) bits.push(`${r.category} categorized`);
  if (r.unmatched) bits.push(`${r.unmatched} not matched yet`);
  return bits.join(" · ");
}

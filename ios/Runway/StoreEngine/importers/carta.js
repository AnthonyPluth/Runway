// Carta: the data addresses its pages load your holdings from.
/* global runway, storeUrl, sleep -- from the other files here (util.js, stores.js) and engine.js */
/* exported importCarta */

// ------------------------------------------------------------------------------------------------ Carta
//
// Carta's pages load your holdings from Carta's own data addresses. The importer notes which ones a page used, reads
// them again (reads only, on carta.com), and sends the replies to Runway, which finds the grants in them and names more
// addresses worth reading (`follow`) and pages worth opening (`open`: the start page only lists your accounts, and each
// portfolio has a page of its own). Runway is also told each page's address, where the web view ended up. Only pages on
// app.carta.com are opened: the rest of carta.com is Carta's public site. When some of the pages won't open, what was read
// is still saved, and the import then fails: it isn't a full one, so the next one tries again.

const CARTA_MAX_PAGES = 12;
const CARTA_PAGE = /portfolio|holding|securit|equity|grant|option|certificate|compan|issuer/i;
const CARTA_NEVER = /logout|log-out|sign-?out|delete|remove|cancel|accept|exercise|consent|download|export|upload|\.pdf/i;

const onCartaApp = (url) => { try { return new URL(storeUrl(url)).hostname === "app.carta.com"; } catch (_) { return false; } };

async function importCarta(progress, Page) {
  const start = await runway("/api/ext/carta/start", {});
  progress("Opening Carta…");
  const page = await Page.open(start.start_url);
  const seen = new Set(), queue = [], toOpen = [], pagesVisited = new Set();
  let sent = 0, skipped = 0;
  const send = async (url, data) => {
    const r = await runway("/api/ext/carta/data", { url, data });
    queue.push(...(r.follow || []));
    toOpen.push(...(r.open || []));
  };
  const readData = async (url) => {
    if (seen.has(url) || CARTA_NEVER.test(url) || sent >= start.max_follow) return;
    seen.add(url);
    try { storeUrl(url); } catch (_) { return; }   // only Carta's own addresses
    const res = await page.run("fetch", url, { headers: { Accept: "application/json" } });
    if (!res.ok || !res.text || !/^\s*[[{]/.test(res.text)) return;
    let data;
    try { data = JSON.parse(res.text); } catch (_) { return; }
    await send(url, data);
    sent++;
  };
  try {
    await sleep(4000);   // Carta's pages load their data after they appear
    let look = await page.run("look");
    if (look.signedOut) throw await page.signIn("Carta");
    const pages = [look.url];
    const worthOpening = (u) => onCartaApp(u) && !CARTA_NEVER.test(u) && !pagesVisited.has(u) && !pages.includes(u);
    for (let p = 0; p < pages.length && p < CARTA_MAX_PAGES; p++) {
      if (p > 0) {
        progress(`Reading Carta page ${p + 1}…`);
        try { await page.navigate(pages[p]); } catch (_) { skipped++; continue; }   // what the others hold is still read and kept
        await sleep(3500);
        look = await page.run("look");
      }
      pagesVisited.add(look.url);
      await send(look.url, { page: true });
      if (!onCartaApp(look.url)) continue;   // Carta sent it off its app: nothing of yours to read there
      for (const [i, text] of look.embedded.entries()) {
        try {
          await send(`${look.url}#embedded-${i}`, JSON.parse(text));
          sent++;
        } catch (_) { /* not JSON */ }
      }
      for (const u of look.used) { progress(`Reading Carta (${sent} replies so far)…`); await readData(u); }
      while (queue.length) await readData(queue.shift());
      pages.splice(p + 1, 0, ...toOpen.splice(0).filter(worthOpening));   // the pages Runway named, before the page's own links
      for (const l of look.links) {
        const clean = l.split("#")[0];
        if (CARTA_PAGE.test(clean) && worthOpening(clean)) pages.push(clean);
      }
    }
  } finally {
    await page.close();
  }
  progress("Saving your equity in Runway…");
  const saved = await runway("/api/ext/carta/finish", skipped ? { skipped } : {});
  if (skipped) throw new Error(`Carta: ${skipped} of its pages wouldn't open, so some holdings may be out of date. Runway will try again.`);
  return saved;
}

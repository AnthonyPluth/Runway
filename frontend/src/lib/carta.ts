/** POST /api/carta/sync: what it read. `saved` is false for a test read (Carta's Playground), which saves nothing. */
export interface CartaSyncResult { companies: number; grants: number; saved?: boolean }

/** The toast after a Carta sync. A read that saved nothing says so, so it isn't taken for one that filled Equity. */
export function cartaSyncMessage(r: CartaSyncResult): string {
  const counts = `${r.companies} compan${r.companies === 1 ? "y" : "ies"}, ${r.grants} grant${r.grants === 1 ? "" : "s"}`;
  return r.saved === false ? `Carta test read: ${counts} (not saved)` : `Carta: ${counts}`;
}

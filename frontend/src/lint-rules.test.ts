// The lint rules in eslint.config.js that keep the web app on its paved paths (lib/act.ts, lib/api.ts,
// lib/accounts.ts): each has code it must flag and code it must leave alone. The code is linted with the real config,
// as the file it says it is, because where a rule applies is part of the rule.
import { fileURLToPath } from "node:url";
import { ESLint } from "eslint";
import { describe, expect, it } from "vitest";

const root = fileURLToPath(new URL("../..", import.meta.url));
const eslint = new ESLint({ cwd: root, overrideConfigFile: `${root}frontend/eslint.config.js` });

/** The rules that flag `code`, one entry per finding, when it's linted as `file` (relative to the repository root). */
async function flagged(code: string, file = "frontend/src/lib/example.ts"): Promise<string[]> {
  const [result] = await eslint.lintText(code, { filePath: `${root}${file}` });
  return result.messages.map((m) => m.ruleId ?? `parse error: ${m.message}`);
}

describe("no (x as Error).message", () => {
  it("flags the cast", async () => {
    expect(await flagged("export const m = (e as Error).message;")).toEqual(["no-restricted-syntax"]);
  });
  it("leaves errMsg and other uses of a cast alone", async () => {
    expect(await flagged('import { errMsg } from "./act";\nexport const m = errMsg(new Error("x"));')).toEqual([]);
    expect(await flagged("export const n = (e as Error).name;")).toEqual([]);
    expect(await flagged("export const m = (e as { message: string }).message;")).toEqual([]);
  });
});

describe("no fetch() outside lib/api.ts", () => {
  it("flags fetch, window.fetch and globalThis.fetch", async () => {
    expect(await flagged('export const r = fetch("/api/x");')).toEqual(["no-restricted-syntax"]);
    expect(await flagged('export const r = window.fetch("/api/x");')).toEqual(["no-restricted-syntax"]);
    expect(await flagged('export const r = globalThis.fetch("/api/x");')).toEqual(["no-restricted-syntax"]);
  });
  it("flags it in a component's script too", async () => {
    expect(await flagged('<script lang="ts">\n  fetch("/api/x");\n</script>\n', "frontend/src/Example.svelte")).toEqual(["no-restricted-syntax"]);
  });
  it("leaves api() alone, and lib/api.ts itself", async () => {
    expect(await flagged('import { api } from "./api";\nexport const r = api("/api/x");')).toEqual([]);
    expect(await flagged('export const r = fetch("/api/x");', "frontend/src/lib/api.ts")).toEqual([]);
  });
});

describe("no .catch(() => {}) without a reason", () => {
  it("flags an empty handler", async () => {
    expect(await flagged("export const p = work().catch(() => {});")).toEqual(["runway/no-silent-catch"]);
    expect(await flagged("export const p = work().catch(function () {});")).toEqual(["runway/no-silent-catch"]);
  });
  it("flags it in the browser check (make verify) too", async () => {
    expect(await flagged("export const p = Promise.resolve().catch(() => {});", "frontend/verify/verify.mjs")).toEqual(["runway/no-silent-catch"]);
    expect(await flagged("export const p = Promise.resolve().catch(() => { /* the page may already have moved on */ });", "frontend/verify/verify.mjs")).toEqual([]);
  });
  it("leaves a handler that says why, or does something", async () => {
    expect(await flagged("export const p = work().catch(() => { /* a failed preload only costs time */ });")).toEqual([]);
    expect(await flagged("export const p = work().catch(() => {\n  // the next check corrects it\n});")).toEqual([]);
    expect(await flagged("export const p = work().catch((e) => report(e));")).toEqual([]);
  });
});

describe("no hand-written account-kind lists", () => {
  it("flags two or more kinds in an array", async () => {
    expect(await flagged('export const cash = ["checking", "savings"];')).toEqual(["no-restricted-syntax"]);
    expect(await flagged('export const some = ["investment", "other", "loan"];')).toEqual(["no-restricted-syntax"]);
  });
  it("flags one in a component's markup too", async () => {
    expect(await flagged('{#each ["credit", "loan"] as k (k)}{k}{/each}\n', "frontend/src/Example.svelte")).toEqual(["no-restricted-syntax"]);
  });
  it("leaves the shared lists, a single kind and other arrays alone", async () => {
    expect(await flagged('import { ACCOUNT_KINDS } from "./accounts";\nexport const all = [...ACCOUNT_KINDS];')).toEqual([]);
    expect(await flagged('export const one = ["credit"];')).toEqual([]);
    expect(await flagged('export const other = ["checking", "weekly"];')).toEqual([]);
    expect(await flagged('export const cash = ["checking", "savings"];', "frontend/src/lib/accounts.ts")).toEqual([]);
    expect(await flagged('expect(["checking", "savings"].map(isCash));', "frontend/src/lib/accounts.test.ts")).toEqual([]);
  });
});

describe("no hand-drawn month arrows outside MonthPicker", () => {
  const prev = '<button aria-label="Previous month">&lt;</button>\n';
  it("flags a button named Previous month or Next month", async () => {
    expect(await flagged(prev, "frontend/src/Example.svelte")).toEqual(["no-restricted-syntax"]);
    expect(await flagged('<button aria-label="Next month">&gt;</button>\n', "frontend/src/Example.svelte")).toEqual(["no-restricted-syntax"]);
  });
  it("flags the shared Button component MonthPicker itself draws them with", async () => {
    expect(await flagged('<script lang="ts">\n  import { Button } from "$lib/components/ui/button";\n</script>\n<Button variant="ghost" size="icon" aria-label="Previous month" onclick={() => {}}>&lt;</Button>\n', "frontend/src/Example.svelte")).toEqual(["no-restricted-syntax"]);
  });
  it("leaves MonthPicker, other labels and the picker's use alone", async () => {
    expect(await flagged(prev, "frontend/src/lib/components/MonthPicker.svelte")).toEqual([]);
    expect(await flagged('<button aria-label="Previous page">&lt;</button>\n', "frontend/src/Example.svelte")).toEqual([]);
    expect(await flagged('<script lang="ts">\n  import MonthPicker from "$lib/components/MonthPicker.svelte";\n</script>\n<MonthPicker month="2026-01" onchange={() => {}} />\n', "frontend/src/Example.svelte")).toEqual([]);
  });
});

// The old tab's name, put together here so this file doesn't spell it out itself.
const OLD = (sep: string) => ["Settings", "Accounts"].join(sep);

describe("no link in words to the Accounts tab Settings no longer has", () => {
  it("flags it in a string, a template, a component's text and an attribute", async () => {
    expect(await flagged(`export const m = "Reconnect in ${OLD(" → ")}.";`)).toEqual(["no-restricted-syntax"]);
    expect(await flagged(`export const m = (n: string) => \`\${n}: fix it in ${OLD(" > ")}\`;`)).toEqual(["no-restricted-syntax"]);
    expect(await flagged(`<p>Add a key in ${OLD(" › ")} first.</p>\n`, "frontend/src/Example.svelte")).toEqual(["no-restricted-syntax"]);
    expect(await flagged(`<a href="#accounts/connections" title="Open ${OLD(" -> ")}">Fix</a>\n`, "frontend/src/Example.svelte")).toEqual(["no-restricted-syntax"]);
  });
  it("leaves Accounts › Connections, Settings → Services and comments alone", async () => {
    expect(await flagged('export const m = "Reconnect in Accounts › Connections.";')).toEqual([]);
    expect(await flagged('export const m = "Add an Ollama address in Settings → Services first.";')).toEqual([]);
    expect(await flagged(`// these were ${OLD(" → ")} until they moved\nexport const m = "#accounts/connections";`)).toEqual([]);
    expect(await flagged(`<!-- the old ${OLD(" → ")} tab -->\n<p>Accounts › Connections</p>\n`, "frontend/src/Example.svelte")).toEqual([]);
  });
});

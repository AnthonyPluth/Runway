// Run with `npm run lint`, which lints from the repository root so this one config also covers the iPhone app's store
// importers and engine page and the server's service worker: plain JavaScript with no build step or package of their own. Paths are relative
// to the repository root for that reason.
import js from "@eslint/js";
import { defineConfig } from "eslint/config";
import svelte from "eslint-plugin-svelte";
import globals from "globals";
import ts from "typescript-eslint";

const FRONTEND = "frontend/**/*.{js,ts,svelte}";

// Runway's own rules: the paved paths (lib/act.ts, lib/api.ts, lib/accounts.ts) that the web app uses for what would
// otherwise be copied page by page. Fix a finding by using the path; where a use is right for a reason, put
// `// eslint-disable-next-line no-restricted-syntax -- <why>` on it. frontend/src/lint-rules.test.ts holds the
// examples that prove each rule fires, and stays quiet on the right code.
const ACCOUNT_KIND = "/^(checking|savings|credit|loan|investment)$/";
// Settings → Accounts is gone: the bank connections are Accounts › Connections, the optional services Settings → Services.
const OLD_ACCOUNTS_TAB = "/Settings\\s*(→|›|>|->)\\s*Accounts/";
const RESTRICTED = {
  errorCast: {
    selector: "MemberExpression[property.name='message'][object.type='TSAsExpression'][object.typeAnnotation.typeName.name='Error']",
    message: "Don't cast to Error to read .message: errMsg(e) from lib/act.ts says what was thrown, whatever it is.",
  },
  fetch: {
    selector: "CallExpression[callee.name='fetch'], CallExpression[callee.object.name=/^(window|globalThis|self)$/][callee.property.name='fetch']",
    message: "Call the server through api() in lib/api.ts (it sends the cookies and headers, and turns a failure into an Error); fetch() belongs only there.",
  },
  accountKinds: {
    selector: `ArrayExpression:has(> Literal[value=${ACCOUNT_KIND}] ~ Literal[value=${ACCOUNT_KIND}])`,
    message: "Don't list account kinds by hand: use ACCOUNT_KINDS, KIND_GROUPS, isCash, isBankKind or isPayingKind from lib/accounts.ts, and add the list there if it's missing.",
  },
  monthButton: {
    selector: "SvelteElement[name.name=/^[Bb]utton$/] > SvelteStartTag > SvelteAttribute[key.name='aria-label'] > SvelteLiteral[value=/^(Previous|Next) month$/]",
    message: "Don't draw a month's arrows by hand: use MonthPicker (lib/components/MonthPicker.svelte), which gives Budget and Reports one picker.",
  },
  oldAccountsTab: {
    selector: [`Literal[value=${OLD_ACCOUNTS_TAB}]`, `TemplateElement[value.raw=${OLD_ACCOUNTS_TAB}]`,
      `SvelteText[value=${OLD_ACCOUNTS_TAB}]`, `SvelteLiteral[value=${OLD_ACCOUNTS_TAB}]`].join(", "),
    message: "Settings has no Accounts tab any more: send people to Accounts › Connections (#accounts/connections) for bank connections, cards, loans and Plaid matching, or to Settings → Services (#setup/services) for Ollama, Logo.dev and the store imports.",
  },
};
const restrict = (...names) => ["error", ...names.map((n) => RESTRICTED[n])];

// `.catch(() => {})` throws a failure away without saying why; a comment inside the braces says why that's right.
const runway = {
  rules: {
    "no-silent-catch": {
      meta: { type: "suggestion", schema: [], messages: { silent: "`.catch(() => {})` swallows the failure without a reason: say in a comment inside why nobody needs to know." } },
      create(context) {
        return {
          CallExpression(node) {
            const { callee, arguments: args } = node;
            const handler = args[0];
            if (callee.type !== "MemberExpression" || callee.property.name !== "catch" || !handler) return;
            if (handler.type !== "ArrowFunctionExpression" && handler.type !== "FunctionExpression") return;
            const body = handler.body;
            if (handler.params.length === 0 && body.type === "BlockStatement" && body.body.length === 0
                && context.sourceCode.getCommentsInside(body).length === 0) {
              context.report({ node: handler, messageId: "silent" });
            }
          },
        };
      },
    },
  },
};

export default defineConfig(
  // The web app builds into runway/static/app.
  { ignores: ["runway/static/app/**", "**/node_modules/**"] },
  js.configs.recommended,
  ts.configs.recommended,
  // The Svelte rules only for the web app: one of them crashes on the importers' classic (non-module) scripts.
  ...svelte.configs.recommended.map((c) => (c.files ? c : { ...c, files: [FRONTEND] })),
  {
    files: [FRONTEND],
    languageOptions: { globals: { ...globals.browser } },
    rules: {
      // `{" · "}` and `{" "}` are deliberate: they keep a separator's spaces next to an {#if} that would trim them.
      "svelte/no-useless-mustaches": "off",
      // It flags every Date, Set and URLSearchParams in a Svelte file, but ours are throwaway locals or memos kept
      // non-reactive on purpose; reactive state here is replaced, not mutated in place.
      "svelte/prefer-svelte-reactivity": "off",
      "no-restricted-syntax": restrict("errorCast", "fetch", "accountKinds", "monthButton", "oldAccountsTab"),
      "runway/no-silent-catch": "error",
    },
    plugins: { runway },
  },
  // lib/api.ts is the one place that calls fetch, and lib/accounts.ts (with its test) the one that lists account kinds.
  { files: ["frontend/src/lib/api.ts"], rules: { "no-restricted-syntax": restrict("errorCast", "accountKinds", "monthButton", "oldAccountsTab") } },
  // MonthPicker.svelte is the one component that draws the Previous month and Next month buttons.
  { files: ["frontend/src/lib/components/MonthPicker.svelte"], rules: { "no-restricted-syntax": restrict("errorCast", "fetch", "accountKinds", "oldAccountsTab") } },
  { files: ["frontend/src/lib/accounts.ts", "frontend/src/lib/accounts.test.ts"], rules: { "no-restricted-syntax": restrict("errorCast", "fetch", "monthButton", "oldAccountsTab") } },
  {
    rules: {
      // A leading underscore marks a name that's unused on purpose (a page's unused route props, `catch (_)`).
      "@typescript-eslint/no-unused-vars": ["error", {
        argsIgnorePattern: "^_", varsIgnorePattern: "^_", caughtErrorsIgnorePattern: "^_",
      }],
    },
  },
  {
    files: ["frontend/*.{js,ts}", "frontend/verify/*.mjs"],
    languageOptions: { globals: { ...globals.node } },
  },
  // The browser check (make verify) is a module outside FRONTEND's extensions: its swallowed failures say why too.
  { files: ["frontend/verify/*.mjs"], rules: { "runway/no-silent-catch": "error" }, plugins: { runway } },
  {
    files: ["frontend/**/*.svelte", "frontend/**/*.svelte.ts"],
    languageOptions: { parserOptions: { parser: ts.parser } },
  },
  {
    // Classic scripts (not modules): the store importers and the engine page the iPhone app loads them in.
    files: ["ios/Runway/StoreEngine/**/*.js"],
    languageOptions: {
      sourceType: "script",
      globals: { ...globals.browser },
    },
  },
  {
    files: ["runway/static/**/*.js"],
    languageOptions: { sourceType: "script", globals: { ...globals.serviceworker } },
  },
);

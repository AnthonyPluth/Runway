# Scripted flows

Each `*.json` file here is a flow that `make verify` runs besides visiting the pages (each saved as a full page, `<page>-<width>.png`, and as its first screen, `<page>-top-<width>.png`), at phone (440×956, an iPhone 17 Pro Max) and desktop (1280×800) widths (or the `viewports` it lists). There is no tablet width. A step that fails saves a `-FAILED-` image to `artifacts/verify/`, which is never committed. A pull request adds steps by adding or editing a file.

```json
{
  "name": "categories-emoji",
  "page": "setup",
  "viewports": ["phone", "desktop"],
  "steps": [
    { "goto": "#setup/categories" },
    { "click": "button[aria-label^='Emoji for ']" },
    { "wait_for": "[role=dialog]" },
    { "screenshot": "picker-open" }
  ]
}
```

- `page` is the route the flow starts on (default `overview`); `viewports` defaults to `phone` and `desktop`; `landscape` (844×390, touch: a phone turned sideways) runs only when a flow lists it.
- `"inherits_page_baseline": true` is for a flow that opens something on an existing page (a confirmation dialog, a sheet), which sees every finding of the page behind it. The page is the flow's `page`, which must then be written out (verify refuses the flow otherwise, and `make fleet-checks` too), and the flow runs only at widths pages are visited at (phone, desktop). A finding of the flow is tolerated when `a11y-baseline.txt` lists the same finding for that page at the same width; one only the flow has fails, and so does any finding of an element inside the dialog (`[role=dialog]`, `[role=alertdialog]`, `[aria-modal=true]`), even one that reads like a line of the page's, so fix it. The flow needs no baseline lines of its own, and none can be added.
- `"signed_in": true` runs the flow signed in: against a demo server with sign-in on (runway/verify.py's `serve`), with a session made for it. Each viewport is a new browser on the same session, so a flow that changes something about the session puts it back at the end.
- `"keys": "set"` or `"keys": "saved"` runs the flow on a demo server with more of the services' keys (runway/verify.py's `key_env`; all made up). Every demo server starts with Google's and Apple Maps' as environment variables, so Email receipts and Store lookup have their rows. `set` adds Plaid's and Carta's, for Plaid's connect buttons and Carta's API; `saved` also has all nine saved in Runway's database, and a Finnhub and a Realie key that are only there, so Settings shows "Keys still saved in Runway" (`settings-keys.json`).
- `"fake_stores": true` runs the flow with the iPhone app's native store bridge (`window.webkit.messageHandlers.runwayStores`) standing in, so Settings shows its Stores card: `fake-stores.mjs` answers every message with one canned status (Amazon signed in, Target needing sign-in, Costco importing, Carta not set up). Made-up values only.
- `"fake_maps": true` runs the flow with stand-ins for Which card?'s store lookup (`fake-maps.mjs`), so it runs end to end with no request reaching Apple: the browser's location, at a made-up spot off Null Island, starts at "prompt", and asking for it waits until the next click anywhere on the page (the flow's stand-in for tapping Allow), after which it's granted until the page is opened again (the second time it's asked for, it can't be found, for the "Couldn’t get your location." line); Apple's MapKit JS script is answered with a stand-in whose points-of-interest search answers with nothing nearby, then one store clearly nearest, then a few close together (the last again after that), and with a 401, which fails the flow, when Runway's token isn't one MapKit JS would take for the page. Every other request to Apple's MapKit hosts is aborted. The demo server `make verify` starts has made-up credentials (runway/verify.py's `key_env`) with the switch off, so the flow turns the lookup on in Settings with its own steps and reloads before Which card? offers it (`which-card-store.json`). Made-up places only.
- A step has one action, and an optional `timeout` in milliseconds (default 10000). Selectors are [Playwright selectors](https://playwright.dev/docs/other-locators) (CSS, `text=…`, `role=…`).
  - `{"goto": "#route"}` opens a route of the app (or a full URL).
  - `{"click": selector}`, `{"fill": {"selector": …, "text": …}}`, `{"press": {"selector": …, "key": "Enter"}}`. A click first waits for a dialog or sheet the step before closed to let go of the page: until it has, the click lands on the closing dialog, and Playwright's retries scroll the page a different way each time.
  - `{"scroll_to": selector}` scrolls it to the middle of the window (and, inside a table that scrolls sideways, to its left edge), so the screenshot after it shows it.
  - `{"wait_for": selector}` waits for it to appear; `{"expect_text": {"selector": …, "text": …}}` fails unless it contains the text.
    `expect_text` reads the text once the selector exists and does not wait for the text to arrive: for content a page loads after it renders (a `{#await}` block), `wait_for` a `text=…` selector first, or a slow runner reads the page before it is filled in.
    `:has-text('…')` ignores case and matches part of a text, so a wait for `Synced` is over at once at "Not synced yet": rule out what was there before (`:has-text('Synced'):not(:has-text('Not synced'))`). A flow whose `expect_text` on the same selector shows the mistake is refused.
  - `{"expect_above": {"selector": …, "above": …}}` fails unless the first match is whole inside the window and ends above the first match of `above` (the floating navigation, say): that is, it is on the first screen.
  - `{"reload": true}` opens the app again (a launch), not just another route.
  - `{"bank": "403"}` sets how the stand-in bank answers from then on (see "The stand-in bank" below): `ok`, `401`, `403`, `500`, `slow` or `partial`. It changes nothing on the page.
  - Keyboard: `{"tab": {"count": 16, "shift": false, "stay_in": "[role=dialog]"}}` presses Tab (Shift+Tab with `shift`) `count` times and fails if focus ever leaves `stay_in`; `{"expect_focus": selector}` fails unless the focused element matches it; `{"expect_inert": selector}` fails unless it is inert (itself or an ancestor).
  - `{"screenshot": "name"}` saves the full page (the window, when a dialog, a sheet or the To review bar is showing) as `flow-<flow name>-<name>-<viewport>.png`.
- A flow also ends with a screenshot, and fails the run on a failed step, a console error or a 5xx response.
- `"expected_errors": ["POST /api/sync 502"]` lists the server errors a flow sets off on purpose (a sync the stand-in bank refuses answers 502), each as `<METHOD> <path> <status>` with a status of 500 or more. Exactly those responses, and the browser's own console line about each, don't fail the flow; any other 5xx still does, and so does a listed one that never comes.
- A flow is also audited for accessibility where it ends (axe, focus rings, and tap targets at phone width: `frontend/verify/a11y.mjs`), at each width it lists, so a sheet or dialog the flow leaves open is checked too. A finding not in `frontend/verify/a11y-baseline.txt` (under the flow's name, or, with `inherits_page_baseline`, its page's at that width) fails the flow.
- A screenshot waits until nothing on the page is still loading (no skeleton, nothing `aria-busy`, no transition moving), and is retaken until two captures in a row match; one that never settles fails the flow. The `expect_text` and `expect_focus` steps since the last action are checked again after it, so a panel that closes while it's captured fails instead of being kept.
- A step's `timeout` is for an idle machine: on a busy one every limit stretches with the load. A flow that fails is run again on fresh demo data (three tries in all).
- **Flows are independent.** Every flow (and every page) runs on a demo server and a fresh copy of the demo data of its own, several at once (`VERIFY_JOBS`), in no fixed order. A flow starts from the demo data as `make verify` seeds it, never from what another flow did, so it must not depend on another flow's data, and its images are the same in a full run, a partial one (`PAGES="<flow>"`), any order and any number of workers (`make verify-twice` checks the last two). A flow that needs something the demo data doesn't have gets it from the seed (`runway/domain/demo.py`, through an option `make verify` passes to `run.py demo`, like `--receipt`) or from its own steps. Its widths run one after the other on the same data, so what it changes at one width is there at the next.
- A flow's name (its file's) picks it alone: `make verify PAGES="categories-emoji"`. It can't be a page's name.

Flows run against the demo data only.

## The stand-in bank

Each demo server has two stand-ins beside it, on loopback ports of their own (`runway/verify.py`'s `start_fakes`, which runs `tests/fakes/`): a SimpleFIN bridge and the price service. Only that demo server talks to them; every other outbound request it makes still goes nowhere. Plaid, Carta, Realie, Finnhub's stream, Logo.dev and the AI provider have no stand-in.

- The bridge has the demo's five accounts under the demo's own connection, plus three purchases the demo doesn't have yet (one still pending), so **Sync now** brings in new transactions (`sync-now.json`).
- The setup token to paste in Accounts › Connections is always `aHR0cHM6Ly9zYW1wbGUtYmFuay5pbnZhbGlkL2NsYWltL2RlbW8tc2V0dXAtdG9rZW4=`. Claiming it gives a connection with one more account, Vacation Savings (`simplefin-connect.json`). Unlike a real bridge, it can be claimed again.
- A `bank` step makes it fail: `401`, `403` and `500` answer every request with that status (`403` is what a bridge answers once access is revoked, and the one the app answers with "Reconnect in Accounts › Connections": `sync-reconnect.json`), `slow` answers after two seconds, `partial` leaves Sample Card Co's accounts out and says that bank needs attention. A flow that makes a sync fail lists the app's 502 under `expected_errors`.
- A sync also matches store orders to the new card transactions, as it does for real, so the demo's Target purchase is split into its receipt's parts afterwards.
- The price service answers for the demo's three holdings with the prices the demo already shows, so a price refresh changes nothing on screen; it has no quote for the S&P 500 fund, so the market reads as closed.

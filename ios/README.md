# Runway for iPhone

A native shell around the Runway web app, ported from Waypoint's (`AnthonyPluth/Waypoint`, `ios/`). The person types the address of their own Runway; the app signs in to it with the system sign-in sheet and shows the web app in a Capacitor web view. Sign-in from the person's side is described in the [iPhone app page](https://anthonypluth.github.io/Runway/start/ios/).

**Status: built and unit-tested in CI, not run on a device or against a real server.** The iOS workflow (`.github/workflows/ios.yml`) builds the app and runs its unit tests on an iPhone simulator on every change to `ios/`. The "iOS TestFlight" workflow signs it and ships it to TestFlight (see below); the bundle id and team in `Config.xcconfig` stay placeholders, because that workflow passes the real ones from its environment. The server side it signs in against (the built-in client, `POST /auth/app-session`) is a separate change to the server (#660): its web session lasts a day and is never renewed by the server, so the shell renews it when the app comes back near or past its `max_age`, and once on a 401.

## Build

Needs a Mac with Xcode 27+ (App Store Connect requires the iOS 27 SDK for uploads from April 2027, ITMS-90725) and [XcodeGen](https://github.com/yonaskolb/XcodeGen) (the workflows use 2.49.0, a release download checked against its SHA-256).

```sh
cd ios
xcodegen          # writes Runway.xcodeproj from project.yml (not committed)
open Runway.xcodeproj
```

Capacitor 8.6.0 comes from Swift Package Manager (`capacitor-swift-pm`, pinned to the tag's commit in `project.yml`, since the project and so its `Package.resolved` are not committed). There is no npm project in `ios/`: nothing runs `npm` or `cap sync`.

Set `RUNWAY_BUNDLE_ID` and `DEVELOPMENT_TEAM` in `Config.xcconfig` (placeholders: `com.anthonypluth.runway`, empty). The bundle identifier must match the one registered in the Apple developer account. The app needs iOS 17 or later (`WKWebsiteDataStore(forIdentifier:)`, see `WebDataStores.swift`).

## App icon

The icon is one 1024x1024 PNG with no transparency (`AppIcon` in `Runway/Assets.xcassets`, the single-size format; iOS rounds the corners). It is the Runway logo (`runway/static/logo.svg`) full bleed, without its rounded corners. The PNG is committed once as `runway/static/ios-icon-1024.png`, one of the places `fleet checks` allows raster images (`image-homes` in `pyproject.toml`); its vector source is `runway/static/ios-icon.svg`. `xcodegen` copies it into the asset catalog (`preGenCommand` in `project.yml`, the copy is not committed), and `ASSETCATALOG_COMPILER_APPICON_NAME` / `CFBundleIconName` name it. App Store Connect refuses a build without it. After changing the SVG, render it again at 1024x1024 with no alpha channel and commit the PNG.

## TestFlight

The "iOS TestFlight" workflow (`.github/workflows/ios-testflight.yml`) archives a signed release, exports an `.ipa` and uploads it to TestFlight. Both iOS workflows run on GitHub's hosted `xcode-27` image, select Xcode 27.2 by path (`DEVELOPER_DIR=/Applications/Xcode_27.2.app/Contents/Developer`) and fail early if it is missing or its iOS SDK is not 27.x; move that path when the image gets a newer Xcode 27 release. If App Store Connect refuses an upload built with 27.2 (ITMS-90534), switch the path to `Xcode_27.1.app`, the image's default.

It starts for a push to `main` that changes `ios/`, `runway/static/ios-icon-1024.png` or the workflow itself, except Markdown files under `ios/`, or by hand (Actions, "iOS TestFlight", Run workflow, on `main`); never for a pull request. A change to the web app alone does not start it: the app loads the person's own server (`webDir` holds only a stub page), so no web files are bundled. Every run waits in the `testflight` environment for a required reviewer to click Approve before it can read the signing secrets; nothing uploads until then. Runs share one concurrency group and never cancel a running one, so two uploads never overlap.

The version people see in TestFlight (`CFBundleShortVersionString`, `MARKETING_VERSION`) is the latest GitHub Release's version without the leading `v`, read when the run starts building, after the approval, and passed to `xcodebuild archive`; nothing is committed back. The job stops with an error, and never uses the `0.1.0` in `Config.xcconfig`, when the latest release cannot be read or its tag is not `vX.Y.Z`. `tests/test_ios_testflight_version.py` runs that step against a fake `gh`. The build number is the run number (`CURRENT_PROJECT_VERSION`), unique and increasing; a re-run of the same run keeps its number, and App Store Connect refuses a second upload with a number it already has, so after a failed run that got as far as uploading, start a new run instead. It uploads with `xcrun altool --upload-app` and an App Store Connect API key. Until the secrets below exist, the workflow stops at its first step and says which are missing.

One-time setup:

1. Join the Apple Developer Program and note the Team ID (Membership details).
2. Register the bundle identifier (Certificates, Identifiers & Profiles, Identifiers) and create the app in App Store Connect with it.
3. Create an Apple Distribution certificate, export it with its private key from Keychain Access as a `.p12` and choose a password.
4. Create an App Store provisioning profile for the bundle identifier and that certificate; download it.
5. In App Store Connect (Users and Access, Integrations), create an API key with the App Manager role and download the `.p8` (Apple gives it once). Note the key ID and issuer ID.
6. In the repository's Settings, Environments, create an environment named `testflight`. Restrict it to the `main` branch and add required reviewers so a run waits for approval.
7. In that environment add these secrets (values are base64 of the file, for example `base64 -i file | pbcopy`):

   | Secret | Holds |
   | --- | --- |
   | `IOS_DIST_CERT_P12_BASE64` | the distribution certificate `.p12`, base64 |
   | `IOS_DIST_CERT_PASSWORD` | the `.p12` password |
   | `IOS_PROVISIONING_PROFILE_BASE64` | the `.mobileprovision`, base64 |
   | `APP_STORE_CONNECT_KEY_ID` | the API key ID |
   | `APP_STORE_CONNECT_ISSUER_ID` | the API issuer ID |
   | `APP_STORE_CONNECT_KEY_P8_BASE64` | the API key `.p8`, base64 |

8. In the same environment add these variables: `DEVELOPMENT_TEAM` (the Team ID) and `RUNWAY_BUNDLE_ID` (the bundle identifier from step 2). The workflow passes them to the build, so `Config.xcconfig` keeps its placeholders.

The signing and upload path has not run for Runway yet.

## What is here

| File | Does |
| --- | --- |
| `RunwayApp.swift` | Entry point: connect screen, or the web view if already connected; the failed screen (Try again, Use another Runway) and the signed-out screen. Renews the web session cookie when the app comes back and it is close to expiring. |
| `LaunchGate.swift` | Runs the launch once at a time, only while active with protected data available, and the launch decision for what the Keychain says (`connected`, `notConnected`, or `unknown` before the first unlock, which shows the failed screen and forgets nothing). |
| `ConnectView.swift` | Asks for the server address and signs in. Plain system form; a designed screen needs the owner's sign-off. |
| `ServerClient.swift` | Talks to the server: address check (`GET /api/state` with no credentials), OAuth metadata (bound to the entered server), token exchange and refresh, revoke, web session. Requests carry `X-Runway: 1`; the app's own `URLSession` keeps no cookies. |
| `SignIn.swift` | `ASWebAuthenticationSession` with PKCE (S256), `state` and `iss` checks, redirect `runway://auth`, ephemeral. |
| `ServerSession.swift` | Keeps the server and tokens in the Keychain (a read that cannot be made, before the first unlock after a restart, is never kept as "no server": `standing()` says `unknown` and reads again later), refreshes tokens one at a time (`SingleFlight`: refresh tokens rotate, and reusing one revokes the grant), hands the web view its session cookie, and signs out (revoking the refresh token, retried later if the server can't be reached, and deleting the web view's data for the server). |
| `UnauthorizedReport.swift` | Script injected into the web view that reports to the shell a same-origin `/api/` answer of 401, a successful `/auth/logout` (the web app's Sign out answers 200) and the main frame showing `/auth/signed-out`, and the checks on that report (main frame of the server's own origin only). Sign out ends the app's sign-in at once; a 401 is renewed first (see "How sign-in works"). |
| `SignedOutView.swift` | The screen shown after sign-out; its button goes back to the connect screen. |
| `ShellViewController.swift` | `CAPBridgeViewController` that loads the person's server instead of bundled files, lets only the server's host navigate in the web view, and registers the 401 report and the native bridges. The web view runs under the status bar and home indicator (`ignoresSafeArea()`, and `ios.contentInset` is `never` in `capacitor.config.json`); the web app pads itself once with `env(safe-area-inset-*)` (`viewport-fit=cover` in `frontend/index.html`). |
| `NavigationGuard.swift` | A Capacitor plugin with no methods that, once the page has reported its Sign out, cancels main-frame navigations off the server's host instead of Capacitor opening them in Safari. |
| `WebBridge.swift` | The seam for native bridges: a `WebBridge` answers a `postMessage` request from the web app with a reply; `OriginBoundBridge` registers it as a `WKScriptMessageHandlerWithReply` that answers only the main frame of the server the shell loaded, while it is still the signed-in one (`BridgeOrigin`). The shell registers `StoresBridge` and `LocationBridge` (`ShellViewController.bridges`). |
| `WebDataStores.swift` | A persistent `WKWebsiteDataStore` per store (`store.amazon` and so on), named and stable across launches, never the main web view's. |
| `StoreRules.swift` | The stores (`StoreID`: name, site, where Sign in starts, its data store's name) and the address rules the importers share with the app: `storeUrl` (`storeURL`), a store's own site (`onSite`) and `signedInAt` (`signedIn(at:)`). `Tests/StoreURLCases.json` holds the cases both the importers' and the app's checks are tested against. |
| `StoreImports.swift` | The store imports' state and schedule (see "Store imports"): set up, needs sign-in, importing, the last result; one import at a time, only in the foreground; which store is due; store sign-ins tied to the Runway they were made for. Kept in `UserDefaults` (never a page, cookie or credential). |
| `StoreEngine.swift` | Runs the store importers: the hidden engine page and the files it may load (`EngineFiles`), its checked requests (`EngineRequest`), a store's page (`StorePage`, its own data store, kept to its own site), and `runway()` as a POST to `/api/ext/` with the app's token that never follows a redirect (`RunwayExt`). |
| `StoreEngine/engine.html`, `engine.js` | The engine page and the adapter that gives the importers `runway`, `store` and a `Page` (`AppPage`). The importers themselves are in `StoreEngine/importers/`. |
| `StoreSignIn.swift` | The native sign-in sheet ("Sign in to <store>", the page's host, Close, back and forward) and its presenter. |
| `StoresBridge.swift` | The `runwayStores` bridge for the web app's Stores card (`status`, `signIn`, `import`, `signOut`, `setCartaEvery`) and the `runway-stores` event the shell sends it on every change. |
| `LocationBridge.swift` | The `runwayLocation` bridge for the web app's Which card?, which finds the store the person is in (see "Location"): `status` (never prompts) and `locate` (iOS's prompt if it hasn't been answered, then one location). `PhoneLocation` is Core Location behind it. |
| `PageLocation.swift` | Whether the page showing may have the location, from the `Permissions-Policy` it was sent with (`PageLocation`), and the web view's navigation delegate that reads it and passes everything on to Capacitor's (`PageNavigation`). |
| `Keychain.swift`, `PKCE.swift` | Helpers. |
| `Tests/RunwayTests.swift` | PKCE (RFC 7636 vector), address normalising, sign-in reply checks, the ephemeral sheet, endpoint binding, web data scope, pending revocations, single-flight, local network retries, the 401 report, the safe-area inset setting. |
| `Tests/LaunchTests.swift` | An unreadable Keychain is not "no server", the launch gate and decision, the launch with a fake `ServerAPI` (cookie installed, renewal first, a 401 or refused renewal signs out and clears the web data, other errors keep the sign-in, one renewal for overlapping callers), and the server's replies (cookie, tokens, `invalid_grant`, the no-sign-in probe, the client's id). |
| `Tests/StoreImportsTests.swift` | The address rules against the shared cases, each store kept to its site, the engine's refusals (other addresses, page commands, Runway paths), the engine page's files and navigation, a store page's separate data store with no Runway script or bridge, desktop pages for Amazon's importer only (the rule, the web view's size off screen and in the sheet, the user agent WebKit sends), the Runway call (token, header, no other address, no redirect), and the schedule (one at a time, needs sign-in then resumed, background stops and resumes, due, resume limit, sign-out, a different Runway). |
| `Tests/LocationBridgeTests.swift` | The location bridge with a fake location: `status` never prompts, `locate` allowed, not asked yet, refused, and with no location in time, overlapping calls, unknown requests refused, a page served with the store lookup off refused with no prompt; each page's `Permissions-Policy` read as it loads; which of Core Location's answers count; the `Info.plist` line that says what the location is for. |
| `Tests/WebBridgeTests.swift` | Which origins a bridge answers, bridges refusing after sign-out or a change of server, the shell registering its scripts, which navigations are cancelled after the web app's Sign out, and separate data stores. |

## How sign-in works

1. `GET <server>/api/state` with no credentials. `200` with a JSON object means the server has no sign-in of its own (`OIDC_ISSUER` unset): the app just opens it.
2. Otherwise read `/.well-known/oauth-authorization-server` (needs `RUNWAY_PUBLIC_URL` on the server; a 404 says so) and open `/oauth/authorize` for the built-in client `rwc_runway_ios`, scope `app`, resource `<issuer>/app`, in the system sheet. The sheet is ephemeral (`prefersEphemeralWebBrowserSession`): iOS shows no "wants to use <server> to Sign In" prompt, but the sheet does not share Safari's cookies, so the person signs in to their provider each time they sign in, then allows the app.
3. The sheet returns `runway://auth?code=…&state=…&iss=…`; the app checks `state` and `iss` and swaps the code for tokens, stored in the Keychain.
4. Each launch, `POST /auth/app-session` with the access token (and `X-Runway: 1`) gives the web view its normal session cookie, from a reply `{name, value, max_age, secure}`. A 401 or 403 there, or `invalid_grant` when renewing, signs out. The shell deletes only the cookie on the phone and makes a new session on each launch, so the server change must end every session `/auth/app-session` made when its grant is revoked and when the person's access lapses (`oidc.access_lapsed`, invariant 2), with tests; "revoking the app's access signs it out" depends on it.
5. While the web app is showing, a `401` from its own `/api/` may only mean its cookie expired while the app was in the background (the page can ask before the foreground renewal runs), so the shell first renews: the access token if needed, then a new `/auth/app-session`, and reloads the page (`ServerSession.recoverWebSession`). If the server refuses that (`invalid_grant`, or 401/403 from `/auth/app-session`), or refuses a page loaded after the renewal within 30 seconds of it (so there is no loop; each report carries its page's `performance.timeOrigin`, and a late 401 from the page that was showing before the renewal doesn't count: that page is reloaded), the shell signs out (revoking the refresh token) and shows "You are signed out of Runway." with a **Sign in** button back to the connect screen. A renewal that can't reach the server keeps the sign-in and the page as they are. The foreground renewal and a refused page's renewal are one single-flight renewal (each `/auth/app-session` answer replaces the grant's earlier session, so it is asked once), the new cookie is installed before either is told it is done, and a 401 from a page that started before that is stale: the page is reloaded and nothing is asked. If a renewal fails without a refusal (the server couldn't be reached, or it answered but the cookie couldn't be installed), the web session is marked as needing renewal, whatever the old cookie's `max_age` says, so the next 401 or return renews again. The web app's own **Sign out** does the same: the server answers its `POST /auth/logout` with 200, not 401, so the shell also treats a successful `/auth/logout` and a main-frame load of `/auth/signed-out` as the end of the session; otherwise the app's tokens would sign the person in again at the next launch. After `/auth/logout` the page goes on to the provider's sign-out page, another host that Capacitor would open in Safari; from the moment the Sign out is reported, the shell cancels main-frame navigations off the server instead (`NavigationGuard`), so the person stays in the app and sees the signed-out screen.


## Store imports

The app runs the importers for Amazon, Target, Costco and Carta itself, signed in to each store in a web view of its own. The maintainer has run the receipt import on a phone, but the imports are lightly tested against real stores: bot checks at Costco and Amazon may still interrupt them.

- **The importers.** `amazon.js`, `target.js`, `costco.js`, `carta.js`, `util.js`, `stores.js` and `page.js` are committed in `StoreEngine/importers/`. `StoreEngine/engine.html` loads them in a web view that is never shown, with `engine.js` giving them `runway(path, body)`, a `Page` (`AppPage`) and `store` (only Target's `targetApi` and `targetLearned`). Their Vitest tests are in `frontend/src/importers/` (`ios-engine.test.ts` runs them the way the engine page does).
- **The engine page has no network of its own.** It is served from the `runway-engine:` scheme with a CSP of `default-src 'none'; script-src runway-engine:`, it can't navigate anywhere else, its data store is not persistent, and everything it does outside its page is a message the app checks (`EngineRequest`): a page command, an address `StoreRules` allows on the running store's own site, or a Runway path under `/api/ext/`.
- **A store's page** is a `WKWebView` with that store's own persistent data store (`WebDataStores`), placed out of sight in the app's window (WebKit slows a web view that isn't in one), with WebKit's own Safari user agent. Amazon's importer opens desktop pages (`StoreLayout`: WebKit's desktop content mode, asked for in each navigation, in a web view 1280 points wide), because Amazon's phone pages have none of the order details Runway can read; every other page of a store's, Amazon's sign-in included, is a phone page. Not tried against Amazon yet: an order that still can't be read says why in its `read_note`. Its main frame loads only `https` pages on the store's domain (its sign-in pages are there too); frames inside it are the store's business; no downloads. The importers' in-page functions run there through `callAsyncJavaScript`, Target's two in the page's own world, the rest in a world of the app's own, so fetches carry the store's cookies. Nothing else is put in a store's pages except, on www.target.com, a longer list of the requests the page made (`performance.setResourceTimingBufferSize`).
- **Frames and requests.** A store is shown as a top-level page, so its "don't show me in a frame" headers don't matter. Target's API calls are found in the page's own list of requests (made longer, above). Not checked against target.com: whether the key and order addresses are found that way.
- **Runway.** `runway()` is a POST from the app's own `URLSession` (no cookies, no cache) to the signed-in server's `/api/ext/...`, with `Authorization: Bearer <access token>` (renewed through `ServerSession`'s single renewal) and `X-Runway: 1`; a redirect is never followed. Runway's 401 for the app's own token (which carries `login`) renews the token once for everyone (`ServerSession.renewedAccessToken`) and asks again; any other 401 renews nothing, since each renewal rotates the refresh token, and the card says Runway needs an update; a refused renewal ends the app's sign-in the way a refused web page does. The app never calls `/auth/app-session` for imports (each call replaces the grant's web session). `/api/ext/` accepts nothing but the app's token; a Runway without sign-in has no token to accept, so the app says store imports need sign-in. No store page ever sees the token or the Runway session.
- **Sign-in.** An importer that meets a signed-out page or robot check (`page.signIn`) keeps that page and ends; the store shows "needs sign-in", and the sheet (`StoreSignIn.swift`) shows that page. Amazon's is a desktop page, so the sheet opens a phone page of its own instead, at Amazon's sign-in and with the same cookies; if the import stopped on an address past the sign-in (a robot check keeps the address of the page it holds back), the first page the sheet loads doesn't close it. The person types into the store's own page; the app only watches the address, and when it is past the sign-in (`signedInAt`) for 1.5 seconds the sheet closes and the store's import starts again (at most three times an hour). An automatic import brings the sheet up by itself once per sign-in; after that the person taps Sign in. Not verified: Password AutoFill and text-message codes in the sheet. "Sign in with Google" inside an app's web view is refused by Google, and passkeys may not work.
- **When imports run.** Only in the foreground (no background modes, no entitlements): five seconds after the web app shows or comes back, each set-up store whose last import is more than 20 hours old (Carta: the Carta choice), one at a time; **Import now** adds one. Going to the background stops the running import, which goes back to the front of the queue. A sign-in sheet stays up (the person may be fetching a code from another app).
- **Store sign-ins and Runway's.** They belong to the Runway they were made for: a sign-out and back in to the same Runway keeps them; **Use another Runway**, or signing in to a different one, deletes every store's data store and record. A deletion WebKit refuses (a web view still holds the store) stays pending, and is tried again when the app comes to the front and before that store's sign-in opens, so a new sign-in never finds the old account.
- **Nothing is logged.** No page, reply or address is written to the log, and the web views are not inspectable.

## Location

The app asks for the location for one thing only: finding the store the person is in, for Which card? with the store lookup on (off by default). `Info.plist`'s `NSLocationWhenInUseUsageDescription` says so on iOS's prompt; without that line iOS shows no prompt and never answers.

- **A bridge rather than WebKit's own geolocation.** That would put a second prompt, for the site, on top of iOS's, and the public way for an app to answer it needs iOS 27. The web app uses the bridge in place of `navigator.geolocation` whenever it is there (`frontend/src/lib/locationBridge.ts`), and in an older build without it offers no store lookup.
- **`status`** answers `{"state": "granted" | "prompt" | "denied"}` and never shows a prompt. **`locate`** asks iOS for When In Use permission if the person hasn't answered yet, then answers `{"latitude", "longitude", "accuracy"}` or `{"error": "denied" | "unavailable"}`. Location Services switched off counts as denied. Calls that overlap share one request.
- **Only while the store lookup is on.** The server sends its page with `Permissions-Policy: geolocation=(self)` only then, and WebKit doesn't hold a native bridge to that header, so the app does (`PageLocation.swift`): it reads the header of each page the web view loads, and on a page without it `status` and `locate` answer denied and iOS is never asked. Each new page starts over.
- **Time.** It gives up 5 seconds after the location is allowed: a location good to 50 m is answered at once, otherwise the best one found by then. It listens to Core Location's updates for that time and then stops them, since `requestLocation()` can take longer than 5 seconds. The time iOS's prompt is up isn't counted; the page gives up after 30 seconds.
- **Nothing kept.** No location is logged or stored, and there is no background location and no Always permission. The page sends it to Apple Maps, never to the Runway server.

Not tried on a phone yet.

## Not built yet

- A sign-out button of the app's own. `ServerSession.signOut` is called by the error screen's **Use another Runway**, when the server says the sign-in is no longer valid and when the web view reports a 401.
- Anything offline: with no connection the app shows the failed screen with Try again.
- Push notifications, a share extension, file downloads in the web view.
- Servers behind a forward-auth proxy, and self-signed certificates (App Transport Security only relaxes local-network addresses).
- Running the app on a simulator or device in CI (the iOS workflow builds it and runs the unit tests only).

## Export compliance (encryption)

`Runway/Info.plist` sets `ITSAppUsesNonExemptEncryption` to `false`. That key answers App Store Connect's export-compliance question once, so it does not ask on every build. It says the app uses only the encryption built into the phone: HTTPS, the Keychain and the system sign-in sheet. The SHA-256 the app computes is PKCE's code challenge (authentication, not encryption of data). This is a judgment, not legal advice; revisit it if the app ever encrypts data itself.

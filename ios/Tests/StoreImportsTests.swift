import WebKit
import XCTest
@testable import Runway

// MARK: - Addresses

final class StoreRulesTests: XCTestCase {
    private struct Cases: Decodable {
        struct Pair: Decodable { var allowed: [String]; var refused: [String] }
        struct SignIn: Decodable { var signedIn: [String]; var notSignedIn: [String] }
        var storeUrl: Pair
        var signedInAt: SignIn
    }

    /// The same cases the importers' `storeUrl` and `signedInAt` are tested against (frontend/src/importers/ios-engine.test.ts).
    private func cases() throws -> Cases {
        let url = try XCTUnwrap(Bundle(for: Self.self).url(forResource: "StoreURLCases", withExtension: "json"))
        return try JSONDecoder().decode(Cases.self, from: Data(contentsOf: url))
    }

    func testStoreAddressesAgreeWithTheImporters() throws {
        let cases = try cases()
        for url in cases.storeUrl.allowed { XCTAssertNotNil(StoreRules.storeURL(url), url) }
        for url in cases.storeUrl.refused { XCTAssertNil(StoreRules.storeURL(url), url) }
        for url in cases.signedInAt.signedIn { XCTAssertTrue(StoreRules.signedIn(at: URL(string: url)), url) }
        for url in cases.signedInAt.notSignedIn { XCTAssertFalse(StoreRules.signedIn(at: URL(string: url)), url) }
        XCTAssertFalse(StoreRules.signedIn(at: nil))
    }

    func testEachStoreKeepsToItsOwnSite() {
        XCTAssertNotNil(StoreRules.storeURL("https://www.amazon.com/x", for: .amazon))
        XCTAssertNil(StoreRules.storeURL("https://app.carta.com/x", for: .amazon), "a Runway reply can't send Amazon's sign-in to Carta")
        XCTAssertNotNil(StoreRules.storeURL("https://api.target.com/x", for: .target))
        XCTAssertNil(StoreRules.storeURL("https://www.costco.com/x", for: .target))
        // The store's own sign-in pages are on its site, so its redirects and links there load.
        XCTAssertTrue(StoreRules.onSite(URL(string: "https://signin.costco.com/x")!, of: .costco))
        XCTAssertTrue(StoreRules.onSite(URL(string: "https://login.app.carta.com/x")!, of: .carta))
        XCTAssertFalse(StoreRules.onSite(URL(string: "https://accounts.google.com/o/oauth2")!, of: .carta))
        XCTAssertFalse(StoreRules.onSite(URL(string: "http://www.amazon.com/")!, of: .amazon))
        XCTAssertFalse(StoreRules.onSite(URL(string: "https://evilamazon.com/")!, of: .amazon))
        XCTAssertFalse(StoreRules.onSite(URL(string: "https://www.amazon.com.evil.example/")!, of: .amazon))
        XCTAssertFalse(StoreRules.onSite(URL(string: "https://u:p@www.amazon.com/")!, of: .amazon))
        for store in StoreID.allCases { XCTAssertTrue(StoreRules.onSite(store.signInStart, of: store)) }
    }

    func testOnlyRealLoadFailuresAreShownInTheSheet() {
        XCTAssertTrue(StorePage.isLoadFailure(URLError(.notConnectedToInternet)))
        XCTAssertTrue(StorePage.isLoadFailure(URLError(.timedOut)))
        XCTAssertTrue(StorePage.isLoadFailure(URLError(.serverCertificateUntrusted)))
        XCTAssertFalse(StorePage.isLoadFailure(URLError(.cancelled)), "replaced by the next load")
        XCTAssertFalse(StorePage.isLoadFailure(NSError(domain: "WebKitErrorDomain", code: 102)), "a link off the store's site, declined")
    }

    func testAStoreWebViewLoadsOnlyItsOwnSiteInTheMainFrame() {
        let amazon = URL(string: "https://www.amazon.com/ap/signin")!
        XCTAssertTrue(StoreNavigation.allows(amazon, mainFrame: true, download: false, store: .amazon))
        XCTAssertFalse(StoreNavigation.allows(URL(string: "https://evil.example/")!, mainFrame: true, download: false, store: .amazon))
        XCTAssertFalse(StoreNavigation.allows(URL(string: "https://runway.example.com/")!, mainFrame: true, download: false, store: .amazon))
        XCTAssertFalse(StoreNavigation.allows(URL(string: "javascript:alert(1)")!, mainFrame: true, download: false, store: .amazon))
        XCTAssertFalse(StoreNavigation.allows(nil, mainFrame: true, download: false, store: .amazon))
        XCTAssertFalse(StoreNavigation.allows(amazon, mainFrame: true, download: true, store: .amazon), "no downloads")
        // A frame inside the store's page (a robot check, a payment form) is the store's business.
        XCTAssertTrue(StoreNavigation.allows(URL(string: "https://captcha.example/")!, mainFrame: false, download: false, store: .amazon))
    }
}

// MARK: - The engine page's requests

final class EngineRequestTests: XCTestCase {
    private func refused(_ body: [String: Any], store: StoreID = .amazon, file: StaticString = #filePath, line: UInt = #line) {
        XCTAssertThrowsError(try EngineRequest.parse(body, store: store), file: file, line: line) { error in
            XCTAssertTrue(error is EngineRefusal, file: file, line: line)
        }
    }

    func testOnlyTheStoresOwnAddressesAreOpenedOrFetched() throws {
        guard case .open(let url) = try EngineRequest.parse(["op": "open", "url": "https://www.amazon.com/cpe/yourpayments/transactions"],
                                                            store: .amazon) else { return XCTFail("not an open") }
        XCTAssertEqual(url.host, "www.amazon.com")
        refused(["op": "open", "url": "https://evil.example/"])
        refused(["op": "open", "url": "https://www.target.com/orders"])
        refused(["op": "open", "url": "javascript:alert(1)"])
        refused(["op": "open"])
        refused(["op": "navigate", "page": 1, "url": "https://evil.example/"])
        for cmd in ["fetch", "go", "costcoFetch"] {
            refused(["op": "run", "page": 1, "cmd": cmd, "args": ["https://evil.example/", [:]]], store: .costco)
            refused(["op": "run", "page": 1, "cmd": cmd, "args": []], store: .costco)
            XCTAssertNoThrow(try EngineRequest.parse(["op": "run", "page": 1, "cmd": cmd, "args": ["https://ecom-api.costco.com/x", [:]]],
                                                     store: .costco))
        }
    }

    func testOnlyTheImportersPageCommandsRun() throws {
        refused(["op": "run", "page": 1, "cmd": "eval", "args": ["1"]])
        refused(["op": "run", "page": 1, "cmd": "readPasswords", "args": []])
        refused(["op": "run", "cmd": "html"])
        guard case .run(_, let command, _) = try EngineRequest.parse(["op": "run", "page": 1, "cmd": "discover", "args": ["x"]], store: .target)
        else { return XCTFail("not a run") }
        XCTAssertTrue(command.inPageWorld)
        XCTAssertFalse(PageCommand.fetch.inPageWorld)
        refused(["op": "somethingElse"])
        refused(["nothing": true])
    }

    func testOnlyRunwaysExtensionCallsAreMade() throws {
        XCTAssertNoThrow(try EngineRequest.parse(["op": "runway", "path": "/api/ext/amazon/order", "body": ["x": 1]], store: .amazon))
        for path in ["/api/state", "/api/ext/../state", "/api/ext//x", "/api/ext/x?y=1", "https://evil.example/api/ext/x",
                     "//evil.example/api/ext/x", "/api/ext/X", "/api/ext/%2e%2e/state", "api/ext/start"] {
            refused(["op": "runway", "path": path, "body": [:]])
        }
        refused(["op": "runway", "path": "/api/ext/start"])
    }

    func testOnlyTargetsOwnValuesAreKept() throws {
        guard case .storeGet(let names) = try EngineRequest.parse(["op": "storeGet", "keys": ["targetApi", "token", "targetLearned"]],
                                                                 store: .target) else { return XCTFail("not a get") }
        XCTAssertEqual(names, ["targetApi", "targetLearned"])
    }

    func testTheImportsResult() {
        XCTAssertEqual(StoreEngine.outcome(["ok": true, "message": "3 orders"]), .done("3 orders"))
        XCTAssertEqual(StoreEngine.outcome(["ok": false, "needsSignIn": true, "message": "Sign in"]), .needsSignIn("Sign in"))
        XCTAssertEqual(StoreEngine.outcome(["ok": false, "message": "Target stopped answering"]), .failed("Target stopped answering"))
        XCTAssertEqual(StoreEngine.outcome(nil), .failed("The import ended without a result. Try again."))
    }
}

// MARK: - The engine page itself

@MainActor
final class EnginePageTests: XCTestCase {
    func testTheAppHoldsTheEnginePageAndTheImporters() {
        for name in EngineFiles.files.union(["importers/page.js"]) { XCTAssertNotNil(StoreEngine.bundled(name), name) }
        let page = String(decoding: StoreEngine.bundled("engine.html") ?? Data(), as: UTF8.self)
        XCTAssertTrue(page.contains("default-src 'none'"), "the engine page has no network of its own")
    }

    func testItServesOnlyItsOwnFiles() {
        XCTAssertEqual(EngineFiles.file(for: URL(string: "runway-engine://app/engine.html")), "engine.html")
        XCTAssertEqual(EngineFiles.file(for: URL(string: "runway-engine://app/importers/amazon.js")), "importers/amazon.js")
        XCTAssertNil(EngineFiles.file(for: URL(string: "runway-engine://app/importers/page.js")))
        XCTAssertNil(EngineFiles.file(for: URL(string: "runway-engine://app/../Info.plist")))
        XCTAssertNil(EngineFiles.file(for: URL(string: "runway-engine://other/engine.html")))
        XCTAssertNil(EngineFiles.file(for: URL(string: "runway-engine://app/engine.html?x=1")))
        XCTAssertNil(EngineFiles.file(for: URL(string: "https://app/engine.html")))
        XCTAssertTrue(EngineFiles.policy.hasPrefix("default-src 'none'"))
    }

    func testItNeverLoadsAnythingElse() {
        XCTAssertTrue(EngineNavigation.allows(StoreEngine.engineURL))
        XCTAssertFalse(EngineNavigation.allows(URL(string: "https://www.amazon.com/")))
        XCTAssertFalse(EngineNavigation.allows(URL(string: "runway-engine://app/engine.js")))
        XCTAssertFalse(EngineNavigation.allows(nil))
    }

    func testAStoresPageHasNoneOfRunwaysSessionOrBridges() {
        let page = StorePage(store: .amazon)
        defer { page.close() }
        let configuration = page.webView.configuration
        XCTAssertFalse(configuration.websiteDataStore === WKWebsiteDataStore.default(), "never the Runway web view's cookies")
        XCTAssertTrue(configuration.websiteDataStore.isPersistent)
        XCTAssertEqual(configuration.websiteDataStore.identifier, WebDataStores.identifier(for: "store.amazon"))
        XCTAssertNotEqual(StorePage(store: .target).webView.configuration.websiteDataStore.identifier,
                          configuration.websiteDataStore.identifier)
        XCTAssertTrue(configuration.userContentController.userScripts.isEmpty, "nothing put in Amazon's pages")
        XCTAssertEqual(page.webView.customUserAgent ?? "", "", "WebKit's own user agent")
        XCTAssertEqual(StorePage(store: .target).webView.configuration.userContentController.userScripts.count, 1)
    }
}

// MARK: - Desktop pages for Amazon's importer

/// Counts the pages a web view has loaded. It decides nothing about them, so WebKit loads what it is asked to, as the web view's
/// configuration says.
@MainActor
private final class Loads: NSObject, WKNavigationDelegate {
    private(set) var finished = 0
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) { finished += 1 }
}

/// Amazon's importer opens desktop pages; its sign-in, and everything of every other store's, is a phone page.
@MainActor
final class StoreLayoutTests: XCTestCase {
    /// Every store's page for every purpose, and whether it is a desktop one.
    private let cases = StoreID.allCases.flatMap { store in
        StorePagePurpose.allCases.map { (store: store, purpose: $0, desktop: store == .amazon && $0 == .importer) }
    }

    func testOnlyAmazonsImporterPagesAreDesktopOnes() {
        XCTAssertEqual(cases.count, 8)
        XCTAssertEqual(StoreLayout.of(.amazon, for: .importer), .desktop)
        XCTAssertEqual(StoreLayout.of(.amazon, for: .signIn), .phone)
        for (store, purpose, desktop) in cases where store != .amazon {
            XCTAssertFalse(desktop)
            XCTAssertEqual(StoreLayout.of(store, for: purpose), .phone, "\(store) \(purpose)")
        }
    }

    func testTheDesktopLayoutAsksWebKitForDesktopPagesAndThePhoneOneForWhatItDoesUnasked() {
        let preferences = WKWebpagePreferences()
        let unasked = preferences.preferredContentMode
        StoreLayout.phone.ask(preferences)
        XCTAssertEqual(preferences.preferredContentMode, unasked)
        StoreLayout.desktop.ask(preferences)
        XCTAssertEqual(preferences.preferredContentMode, .desktop)
    }

    func testAnImportersPageIsItsLayoutsSizeOffScreen() {
        for store in StoreID.allCases {
            let page = StorePage(store: store, for: .importer)
            defer { page.close() }
            page.goOffscreen()
            XCTAssertTrue(page.webView.superview === OffscreenHost.container)
            XCTAssertLessThan(OffscreenHost.container.frame.minX + page.webView.frame.maxX, 0, "out of sight")
            if store == .amazon {
                XCTAssertGreaterThanOrEqual(page.webView.frame.width, 1280)
                XCTAssertGreaterThanOrEqual(page.webView.frame.height, 800)
            } else {
                XCTAssertEqual(page.webView.frame, CGRect(x: 0, y: 0, width: 390, height: 844), store.name)
            }
        }
    }

    func testTheSheetGivesAmazonsSignInItsOwnSizeAndTheNextImportIsDesktopAgain() {
        let importing = StorePage(store: .amazon, for: .importer)
        importing.goOffscreen()
        let page = StoreSignInPresenter.page(for: .amazon, kept: importing)
        importing.close()
        let sheet = StoreSignInController(page: page) { _ in }
        sheet.view.frame = CGRect(x: 0, y: 0, width: 390, height: 700)
        sheet.view.layoutIfNeeded()
        XCTAssertTrue(page.webView.superview === sheet.view)
        XCTAssertEqual(page.webView.frame, sheet.view.safeAreaLayoutGuide.layoutFrame)
        XCTAssertEqual(page.webView.frame.width, 390)
        page.close()
        let next = StorePage(store: .amazon, for: .importer)
        defer { next.close() }
        next.goOffscreen()
        XCTAssertEqual(next.webView.frame.size, StoreLayout.desktop.size)
    }

    func testTheSheetShowsThePageTheImportStoppedOnUnlessItIsADesktopOne() {
        for store in StoreID.allCases {
            let kept = StorePage(store: store, for: .importer)
            defer { kept.close() }
            let shown = StoreSignInPresenter.page(for: store, kept: kept)
            defer { shown.close() }
            XCTAssertEqual(shown === kept, store != .amazon, store.name)
            XCTAssertEqual(shown.layout, .phone, store.name)
            // The same sign-in either way: the store's own cookies.
            XCTAssertEqual(shown.webView.configuration.websiteDataStore.identifier, kept.webView.configuration.websiteDataStore.identifier)
            let new = StoreSignInPresenter.page(for: store, kept: nil)
            defer { new.close() }
            XCTAssertEqual(new.layout, .phone, store.name)
        }
    }

    func testEachPagesWebViewIsSetToItsLayoutForEveryLoad() {
        let unasked = WKWebViewConfiguration().defaultWebpagePreferences.preferredContentMode
        XCTAssertNotEqual(unasked, .desktop)
        for (store, purpose, desktop) in cases {
            let page = StorePage(store: store, for: purpose)
            defer { page.close() }
            let mode = page.webView.configuration.defaultWebpagePreferences.preferredContentMode
            XCTAssertEqual(mode, desktop ? .desktop : unasked, "\(store) \(purpose)")
        }
    }

    /// WebKit's own user agent for the layout: a Mac's for a desktop page, an iPhone's for a phone one.
    private func assertUserAgent(_ agent: String, isDesktop desktop: Bool, _ name: String, line: UInt = #line) {
        XCTAssertEqual(agent.contains("Macintosh"), desktop, "\(name): \(agent)", line: line)
        XCTAssertEqual(agent.contains("iPhone"), !desktop, "\(name): \(agent)", line: line)
        XCTAssertFalse(agent.contains("Runway"), "\(name): \(agent)", line: line)
    }

    /// The user agent a page finds in WebKit, with none set by the app: a made-up page at the store's own address, let through by
    /// the app's own delegate, with no store asked for anything. Not `about:blank`: when that is a web view's first load, WebKit
    /// doesn't wait for the answer that carries the layout.
    func testWebKitLoadsEachPageInItsLayout() async throws {
        for (store, purpose, desktop) in cases {
            let name = "\(store) \(purpose)"
            let page = StorePage(store: store, for: purpose)
            defer { page.close() }
            var loaded = false
            page.onLoad = { _ in loaded = true }
            page.webView.loadHTMLString("<!doctype html><title>x</title>", baseURL: store.signInStart)
            try await waitUntil { loaded }
            XCTAssertTrue(loaded, "\(name) didn't load")
            let answer = try await page.webView.callAsyncJavaScript("return navigator.userAgent;", arguments: [:], in: nil, contentWorld: .page)
            assertUserAgent(try XCTUnwrap(answer as? String), isDesktop: desktop, name)
            XCTAssertEqual(page.webView.customUserAgent ?? "", "", name)
        }
    }

    /// The user agent a store is sent, which is what it chooses its layout by: read from the requests a web server on this machine
    /// gets. The app's delegate lets a store's web view load only the store's own site, so the test's stands in for it here.
    func testAStoreIsAskedForEachPageInItsLayout() async throws {
        let server = try LoopbackServer()
        defer { server.stop() }
        let address = try await server.address()
        for (store, purpose, desktop) in cases {
            let name = "\(store) \(purpose)"
            let path = "/\(store)/\(purpose)"
            let page = StorePage(store: store, for: purpose)
            defer { page.close() }
            let loads = Loads()
            page.webView.navigationDelegate = loads
            page.webView.load(URLRequest(url: try XCTUnwrap(URL(string: address + path))))
            try await waitUntil { loads.finished == 1 }
            // And one the page goes on to by itself, as a store's link or script does.
            _ = try await page.webView.callAsyncJavaScript("location.href = next;", arguments: ["next": path + "/next"], in: nil,
                                                           contentWorld: .page)
            try await waitUntil { loads.finished == 2 }
            for asked in [path, path + "/next"] {
                assertUserAgent(try XCTUnwrap(server.userAgent(askingFor: asked), "\(asked) wasn't asked for"), isDesktop: desktop, name)
            }
        }
    }

    func testARobotCheckAtAnAddressPastTheSignInDoesNotCloseTheSheet() {
        let payments = StoreID.amazon.signInStart
        let signIn = URL(string: "https://www.amazon.com/ap/signin")
        // The import stopped on the sign-in page: past it, the person is through.
        var watch = SignInWatch(stoppedAt: signIn)
        XCTAssertFalse(watch.looksAtThePage)
        XCTAssertFalse(watch.isThrough(signIn))
        XCTAssertTrue(watch.isThrough(payments))
        // It stopped on a robot check at the payments page's own address: that page loading in the sheet may be the check again.
        watch = SignInWatch(stoppedAt: payments)
        XCTAssertTrue(watch.looksAtThePage)
        XCTAssertFalse(watch.isThrough(payments, asking: true))
        XCTAssertFalse(watch.isThrough(payments, asking: true), "a wrong answer: the check again")
        XCTAssertFalse(watch.isThrough(payments, asking: nil), "a page that couldn't say")
        XCTAssertTrue(watch.isThrough(payments, asking: false), "answered")
        // Or Amazon asks for the sign-in first.
        XCTAssertFalse(watch.isThrough(signIn, asking: true))
        XCTAssertFalse(watch.isThrough(signIn, asking: false))
        // The person tapped Sign in with no import behind it, or the sheet shows the import's own page.
        for watch in [SignInWatch(), SignInWatch(stoppedAt: nil)] {
            XCTAssertFalse(watch.looksAtThePage)
            XCTAssertTrue(watch.isThrough(payments))
        }
    }

    // Made-up pages, shown at Amazon's payments address without asking Amazon for anything.
    private static let robotCheck = #"""
    <html><head><title>Robot Check</title></head><body><form action="/errors/validateCaptcha"><input id="captchacharacters"></form></body></html>
    """#
    private static let signInForm = #"""
    <html><body><form name="signIn" method="post" action="https://www.amazon.com/ap/signin"><input id="ap_email"></form></body></html>
    """#
    private static let paymentsPage = #"""
    <html><head><title>Your Payments</title></head><body><a href="https://www.amazon.com/ap/signin">Switch accounts</a></body></html>
    """#

    private func show(_ html: String, in page: StorePage) {
        page.webView.loadHTMLString(html, baseURL: StoreID.amazon.signInStart)
    }

    private func waitUntil(_ done: () -> Bool) async throws {
        for _ in 0..<1500 where !done() { try await Task.sleep(nanoseconds: 10_000_000) }
    }

    func testAmazonsRobotCheckAndSignInFormAreKnownAtAnAddressPastTheSignIn() async throws {
        for (html, expected) in [(Self.robotCheck, true), (Self.signInForm, true), (Self.paymentsPage, false)] {
            let page = StorePage(store: .amazon, for: .signIn)
            defer { page.close() }
            var loaded = false
            page.onLoad = { _ in loaded = true }
            show(html, in: page)
            try await waitUntil { loaded }
            XCTAssertTrue(StoreRules.signedIn(at: page.webView.url), "the address says signed in")
            let asking = await page.isAsking()
            XCTAssertEqual(asking, expected, html)
        }
    }

    func testTheSheetClosesWhenItsFirstPageAfterARobotCheckIsAlreadySignedIn() async throws {
        var ended: StoreSignInController.End?
        let page = StorePage(store: .amazon, for: .signIn)
        let sheet = StoreSignInController(page: page, watch: SignInWatch(stoppedAt: StoreID.amazon.signInStart)) { ended = $0 }
        defer { sheet.finish(.closed(loadFailed: false)) }
        sheet.loadViewIfNeeded()
        show(Self.paymentsPage, in: page)
        try await waitUntil { ended != nil }
        XCTAssertEqual(ended, .signedIn)
    }

    func testTheSheetStaysOnARobotCheckAndClosesOnThePagePastIt() async throws {
        var ended: StoreSignInController.End?
        let page = StorePage(store: .amazon, for: .signIn)
        let sheet = StoreSignInController(page: page, watch: SignInWatch(stoppedAt: StoreID.amazon.signInStart)) { ended = $0 }
        defer { sheet.finish(.closed(loadFailed: false)) }
        sheet.loadViewIfNeeded()
        show(Self.robotCheck, in: page)
        try await Task.sleep(nanoseconds: 2 * StoreSignInController.settle)
        let asking = await page.isAsking()
        XCTAssertEqual(asking, true, "the check has loaded")
        XCTAssertTrue(StoreRules.signedIn(at: page.webView.url), "at an address that says signed in")
        XCTAssertNil(ended, "not answered yet")
        show(Self.paymentsPage, in: page)
        try await waitUntil { ended != nil }
        XCTAssertEqual(ended, .signedIn)
    }
}

// MARK: - Runway

final class RunwayExtTests: XCTestCase {
    private let server = URL(string: "https://runway.example.com")!

    func testRunwaysLastImportsAreRead() {
        let last = RunwayExt.parseLast(["amazon": "2026-12-07T09:00:00-06:00", "target": NSNull(), "costco": "yesterday",
                                        "carta": "2026-12-01"])
        XCTAssertEqual(last[.amazon], ISO8601DateFormatter().date(from: "2026-12-07T15:00:00Z"))
        XCTAssertNil(last[.target])
        XCTAssertNil(last[.costco])
        XCTAssertEqual(last[.carta], Calendar(identifier: .gregorian).date(from: DateComponents(year: 2026, month: 12, day: 1)))
        let fractional = RunwayExt.parseLast(["amazon": "2026-12-07T09:00:00.250Z"])[.amazon]?.timeIntervalSince1970 ?? 0
        XCTAssertEqual(fractional, ISO8601DateFormatter().date(from: "2026-12-07T09:00:00Z")!.timeIntervalSince1970 + 0.25, accuracy: 0.001)
    }

    func testTheCallGoesOnlyToTheServerWithTheAppsToken() throws {
        let request = try RunwayExt.request(server: server, path: "/api/ext/start", body: ["retailer": "amazon"], token: "rwa_test")
        XCTAssertEqual(request.url?.absoluteString, "https://runway.example.com/api/ext/start")
        XCTAssertEqual(request.httpMethod, "POST")
        XCTAssertEqual(request.value(forHTTPHeaderField: "Authorization"), "Bearer rwa_test")
        XCTAssertEqual(request.value(forHTTPHeaderField: "X-Runway"), "1")
        XCTAssertEqual(request.value(forHTTPHeaderField: "Content-Type"), "application/json")
        XCTAssertEqual(try JSONSerialization.jsonObject(with: request.httpBody ?? Data()) as? [String: String], ["retailer": "amazon"])
        let local = try RunwayExt.request(server: URL(string: "http://192.168.1.20:8765/")!, path: "/api/ext/ping", body: [:], token: nil)
        XCTAssertEqual(local.url?.absoluteString, "http://192.168.1.20:8765/api/ext/ping")
        XCTAssertNil(local.value(forHTTPHeaderField: "Authorization"), "a server without a sign-in gets no token")
    }

    func testNoOtherAddressIsCalled() {
        for path in ["/api/state", "@evil.example/api/ext/x", "/api/ext/..", "/api/ext/x#y", ".evil.example/api/ext/x"] {
            XCTAssertThrowsError(try RunwayExt.request(server: server, path: path, body: [:], token: "rwa_test"), path)
        }
        XCTAssertTrue(RunwayExt.allows("/api/ext/carta/data"))
        XCTAssertFalse(RunwayExt.allows("/api/ext/"))
    }

    func testOnlyARefusalOfTheAppsOwnTokenIsWorthARenewal() {
        // #662's answer to an app token it won't take.
        XCTAssertTrue(RunwayExt.refusedAppToken(["status": 401, "data": ["error": "Sign in to Runway again.", "login": "/auth/login"]]))
        // A Runway without #662 reads the app's token as the extension's key: renewing would only rotate the refresh token.
        XCTAssertFalse(RunwayExt.refusedAppToken(["status": 401, "data": ["error": "Runway doesn't know this key."]]))
        XCTAssertFalse(RunwayExt.refusedAppToken(["status": 200, "data": ["login": "/auth/login"]]))
        XCTAssertFalse(RunwayExt.refusedAppToken(["status": 401]))
    }

    private final class Calls: @unchecked Sendable {
        var posts: [String?] = []
        var renewals = 0
        var signedOut = 0
    }

    private func call(_ calls: Calls, answers: [[String: Any]], token: String? = "rwa_old", credentialsFail: Bool = false,
                      renewalFails: Bool = false) async throws -> [String: Any] {
        var answers = answers
        return try await RunwayExt.call(
            path: "/api/ext/start", body: ["retailer": "amazon"],
            credentials: {
                if credentialsFail { throw ServerError.signedOut }
                return (self.server, token)
            },
            renew: { _ in
                calls.renewals += 1
                if renewalFails { throw ServerError.signedOut }
                return "rwa_new"
            },
            post: { request in
                calls.posts.append(request.value(forHTTPHeaderField: "Authorization"))
                return answers.removeFirst()
            },
            signedOut: { calls.signedOut += 1 })
    }

    func testAnAppTokenRefusalIsRenewedOnceAndAskedAgain() async throws {
        let calls = Calls()
        let reply = try await call(calls, answers: [["status": 401, "data": ["login": "/auth/login"]], ["status": 200, "data": ["ok": true]]])
        XCTAssertEqual(reply["status"] as? Int, 200)
        XCTAssertEqual(calls.posts, ["Bearer rwa_old", "Bearer rwa_new"])
        XCTAssertEqual(calls.renewals, 1)
        XCTAssertEqual(calls.signedOut, 0)
    }

    func testAnswersAreReturnedWithoutARenewal() async throws {
        for answer: [String: Any] in [["status": 200, "data": [:]], ["status": 401, "data": ["error": "Runway doesn't know this key."]]] {
            let calls = Calls()
            let reply = try await call(calls, answers: [answer])
            XCTAssertEqual(reply["status"] as? Int, answer["status"] as? Int)
            XCTAssertEqual(calls.posts.count, 1)
            XCTAssertEqual(calls.renewals, 0, "a Runway that reads the token as the extension's key: no rotation spent")
        }
    }

    func testARefusedSignInTellsTheShell() async {
        for (credentialsFail, renewalFails) in [(true, false), (false, true)] {
            let calls = Calls()
            do {
                _ = try await call(calls, answers: [["status": 401, "data": ["login": "/auth/login"]]],
                                   credentialsFail: credentialsFail, renewalFails: renewalFails)
                XCTFail("went on after a refused sign-in")
            } catch {
                XCTAssertEqual(error as? EngineRefusal, EngineRefusal("Sign in to Runway again."))
            }
            XCTAssertEqual(calls.signedOut, 1)
        }
    }

    func testNoTokenNoCall() async {
        let calls = Calls()
        do {
            _ = try await call(calls, answers: [], token: nil)
            XCTFail("called without a token")
        } catch {}
        XCTAssertEqual(calls.posts, [])
        XCTAssertEqual(calls.signedOut, 0)
    }

    func testRedirectsAreNeverFollowed() {
        let refuser = RedirectRefuser()
        let response = HTTPURLResponse(url: server, statusCode: 302, httpVersion: nil, headerFields: ["Location": "https://evil.example/"])!
        var followed: URLRequest? = URLRequest(url: server)
        refuser.urlSession(URLSession.shared, task: URLSession.shared.dataTask(with: server), willPerformHTTPRedirection: response,
                           newRequest: URLRequest(url: URL(string: "https://evil.example/")!)) { followed = $0 }
        XCTAssertNil(followed)
        XCTAssertNil(RunwayExt.session.configuration.httpCookieStorage, "no cookies")
        XCTAssertNil(RunwayExt.session.configuration.urlCache)
        XCTAssertTrue(RunwayExt.session.delegate is RedirectRefuser)
    }
}

private final class RenewingAPI: ServerAPI, @unchecked Sendable {
    var refreshes = 0
    var refuse = false

    func endpoints(_ server: URL) async throws -> Endpoints {
        let base = server.absoluteString
        return Endpoints(issuer: base, authorizationEndpoint: URL(string: base + "/oauth/authorize")!,
                         tokenEndpoint: URL(string: base + "/oauth/token")!, revocationEndpoint: URL(string: base + "/oauth/revoke")!)
    }

    func refresh(_ refreshToken: String, endpoints: Endpoints) async throws -> Tokens {
        refreshes += 1
        try? await Task.sleep(nanoseconds: 20_000_000)
        if refuse { throw ServerError.signedOut }
        return Tokens(accessToken: "rwa_new\(refreshes)", refreshToken: "rwr_new\(refreshes)", expiresAt: Date().addingTimeInterval(3600))
    }

    func webCookie(_ server: URL, accessToken: String) async throws -> WebCookie { throw ServerError.notRunway }
    func revoke(_ refreshToken: String, endpoints: Endpoints) async -> Bool { true }
}

/// Runway refused an import's token before its expiry: renewed once for everyone, then the sign-in ends if that is refused too.
final class RefusedTokenTests: XCTestCase {
    private let server = URL(string: "https://runway.example.com")!

    private func session(_ api: RenewingAPI) -> ServerSession {
        ServerSession(api: api, restoring: (server, Tokens(accessToken: "rwa_old", refreshToken: "rwr_old", expiresAt: Date().addingTimeInterval(3600))),
                      installCookie: { _, _ in }, clearWebData: { _ in })
    }

    func testARefusedTokenIsRenewedOnceForEveryone() async throws {
        let api = RenewingAPI()
        let session = session(api)
        async let first = session.renewedAccessToken(replacing: "rwa_old")
        async let second = session.renewedAccessToken(replacing: "rwa_old")
        let tokens = try await [first, second]
        XCTAssertEqual(tokens, ["rwa_new1", "rwa_new1"])
        XCTAssertEqual(api.refreshes, 1)
        // A caller still holding the old token gets the new one without another renewal.
        let late = try await session.renewedAccessToken(replacing: "rwa_old")
        XCTAssertEqual(late, "rwa_new1")
        XCTAssertEqual(api.refreshes, 1)
    }

    func testAnExpiringTokenWhoseRenewalIsRefusedEndsTheSignInAndTellsTheShell() async {
        let api = RenewingAPI()
        api.refuse = true
        let session = ServerSession(api: api, restoring: (server, Tokens(accessToken: "rwa_old", refreshToken: "rwr_old",
                                                                         expiresAt: Date().addingTimeInterval(30))),
                                    installCookie: { _, _ in }, clearWebData: { _ in })
        do {
            _ = try await session.importCredentials()
            XCTFail("an expiring token whose renewal is refused still worked")
        } catch {
            XCTAssertEqual(error as? ServerError, .signedOut)
        }
        XCTAssertEqual(api.refreshes, 1)
        let told = expectation(forNotification: .webViewUnauthorized, object: nil) { note in
            note.object as? WebSessionReport == .refused(pageStarted: nil)
        }
        StoreEngine.reportSignInEnded()
        await fulfillment(of: [told], timeout: 1)
    }

    func testARefusedRenewalEndsTheSignIn() async {
        let api = RenewingAPI()
        api.refuse = true
        let session = session(api)
        do {
            _ = try await session.renewedAccessToken(replacing: "rwa_old")
            XCTFail("renewed")
        } catch {
            XCTAssertEqual(error as? ServerError, .signedOut)
        }
        do {
            _ = try await session.importCredentials()
            XCTFail("still signed in")
        } catch {
            XCTAssertEqual(error as? ServerError, .signedOut)
        }
    }
}

// MARK: - When imports run

@MainActor
private final class FakeRunner: ImportRunning {
    var started: [StoreID] = []
    var outcomes: [ImportOutcome] = []
    var holding = false
    var cancels = 0
    var discarded: [StoreID] = []
    private var gate: CheckedContinuation<ImportOutcome, Never>?

    func run(_ store: StoreID, progress: @escaping @MainActor (String) -> Void) async -> ImportOutcome {
        started.append(store)
        progress("Reading \(store.name)…")
        if holding { return await withCheckedContinuation { gate = $0 } }
        return outcomes.isEmpty ? .done("1 orders") : outcomes.removeFirst()
    }

    var waiting: Bool { gate != nil }

    func release(_ outcome: ImportOutcome) {
        gate?.resume(returning: outcome)
        gate = nil
    }

    func cancel() {
        cancels += 1
        release(.cancelled)
    }

    func discardSignInPage(_ store: StoreID) { discarded.append(store) }
}

@MainActor
private final class FakePresenter: SignInPresenting {
    var showing: StoreID?
    var shown: [StoreID] = []
    func present(_ store: StoreID) {
        showing = store
        shown.append(store)
    }
    func dismiss() { showing = nil }
}

private final class ServerBox: @unchecked Sendable {
    var url: URL? = URL(string: "https://runway.example.com")
}

@MainActor
final class StoreImportsTests: XCTestCase {
    private var runner: FakeRunner!
    private var presenter: FakePresenter!
    private var defaults: UserDefaults!
    private var server: ServerBox!
    private var removed: [StoreID] = []
    /// How many deletions WebKit refuses before it lets one through.
    private var refusals = 0
    private var clock = Date(timeIntervalSince1970: 1_800_000_000)
    private var suite = ""

    override func setUp() async throws {
        runner = FakeRunner()
        presenter = FakePresenter()
        suite = "StoreImportsTests.\(UUID().uuidString)"
        defaults = UserDefaults(suiteName: suite)
        server = ServerBox()
        removed = []
        refusals = 0
        StoreImports.foregroundDelay = 0
    }

    override func tearDown() async throws {
        defaults.removePersistentDomain(forName: suite)
    }

    private func make() -> StoreImports {
        let box = server!
        let imports = StoreImports(runner: runner, presenter: presenter, defaults: defaults, currentServer: { box.url },
                                   removeData: { [weak self] store in
                                       guard let self else { return true }
                                       self.removed.append(store)
                                       if self.refusals > 0 { self.refusals -= 1; return false }
                                       return true
                                   })
        imports.now = { [unowned self] in self.clock }
        return imports
    }

    private func settle() async {
        for _ in 0..<5 {
            try? await Task.sleep(nanoseconds: 20_000_000)
            await Task.yield()
        }
    }

    private func state(_ imports: StoreImports, _ store: StoreID) -> StoreStatus.State? {
        imports.status.stores.first { $0.id == store }?.state
    }

    /// Signs the store in through its sheet, and lets the import that follows finish.
    private func setUp(_ imports: StoreImports, _ store: StoreID) async {
        imports.signedIn(store)
        await settle()
    }

    func testAStoreNotSetUpAsksForItsSignInFirst() async {
        let imports = make()
        imports.foregrounded()
        await settle()
        XCTAssertEqual(state(imports, .amazon), .notSetUp)
        XCTAssertTrue(runner.started.isEmpty, "nothing set up, nothing imported")
        await imports.importNow("amazon")
        XCTAssertEqual(presenter.shown, [.amazon])
        XCTAssertTrue(runner.started.isEmpty)
    }

    func testSigningInImportsTheStore() async {
        let imports = make()
        imports.foregrounded()
        await setUp(imports, .amazon)
        XCTAssertEqual(runner.started, [.amazon])
        XCTAssertEqual(state(imports, .amazon), .signedIn)
        let last = imports.status.stores[0].last
        XCTAssertEqual(last?.ok, true)
        XCTAssertEqual(last?.message, "1 orders")
        XCTAssertEqual(imports.status.json["running"] as? NSNull, NSNull())
    }

    func testOneImportAtATime() async {
        let imports = make()
        imports.foregrounded()
        await setUp(imports, .amazon)
        await setUp(imports, .target)
        runner.started = []
        runner.holding = true
        await imports.importNow("all")
        await settle()
        XCTAssertEqual(runner.started, [.amazon], "Target waits for Amazon")
        XCTAssertEqual(imports.running, .amazon)
        XCTAssertEqual(state(imports, .amazon), .importing)
        XCTAssertEqual(imports.status.stores[0].progress, "Reading Amazon…")
        await imports.importNow("amazon")
        await settle()
        XCTAssertEqual(runner.started, [.amazon], "a second Import now doesn't start another")
        runner.release(.done("2 orders"))
        await settle()
        XCTAssertEqual(runner.started, [.amazon, .target])
        runner.release(.done("3 orders"))
        await settle()
        XCTAssertNil(imports.running)
    }

    func testNeedsSignInThenResumes() async {
        let imports = make()
        imports.foregrounded()
        await setUp(imports, .costco)
        runner.outcomes = [.needsSignIn("Sign in to Costco to carry on.")]
        await imports.importNow("costco")
        await settle()
        XCTAssertEqual(state(imports, .costco), .needsSignIn)
        XCTAssertEqual(presenter.shown, [.costco], "asked for by the person: the sheet comes up")
        XCTAssertEqual(imports.status.stores[2].last?.message, "Sign in to Costco to carry on.")
        presenter.showing = nil
        clock += 60
        imports.signedIn(.costco)
        await settle()
        XCTAssertEqual(runner.started, [.costco, .costco, .costco], "the import starts again past the sign-in")
        XCTAssertEqual(state(imports, .costco), .signedIn)
        XCTAssertEqual(imports.status.stores[2].last?.ok, true)
    }

    func testAnAutomaticImportBringsTheSheetUpOnlyOnce() async {
        let imports = make()
        imports.foregrounded()
        await setUp(imports, .target)
        clock += 86_400
        runner.outcomes = [.needsSignIn("Sign in to Target to carry on.")]
        imports.foregrounded()
        await settle()
        XCTAssertEqual(presenter.shown, [.target])
        presenter.showing = nil
        XCTAssertEqual(state(imports, .target), .needsSignIn)
        // Waiting for its sign-in: not imported by itself again, and the sheet doesn't come back by itself.
        clock += 86_400
        imports.foregrounded()
        await settle()
        XCTAssertEqual(runner.started, [.target, .target])
        XCTAssertEqual(presenter.shown, [.target])
        // The person taps Sign in: it comes up.
        await imports.signIn(.target)
        XCTAssertEqual(presenter.shown, [.target, .target])
    }

    func testASignInNotShownIsLetGo() async {
        let imports = make()
        imports.foregrounded()
        await setUp(imports, .amazon)
        presenter.showing = .carta   // another store's sheet is up
        runner.outcomes = [.needsSignIn("Sign in to Amazon to carry on.")]
        await imports.importNow("amazon")
        await settle()
        XCTAssertEqual(runner.discarded, [.amazon])
        XCTAssertEqual(presenter.shown, [])
    }

    func testGoingToTheBackgroundStopsTheImportAndItResumesNextTime() async {
        let imports = make()
        imports.foregrounded()
        await setUp(imports, .amazon)
        runner.holding = true
        await imports.importNow("amazon")
        await settle()
        XCTAssertTrue(runner.waiting)
        imports.backgrounded()
        await settle()
        XCTAssertEqual(runner.cancels, 1)
        XCTAssertNil(imports.running)
        XCTAssertEqual(imports.status.stores[0].last?.message, "1 orders", "a stopped import records nothing")
        XCTAssertEqual(imports.queue.map(\.store), [.amazon], "waiting for next time")
        runner.holding = false
        imports.foregrounded()
        await settle()
        XCTAssertEqual(runner.started, [.amazon, .amazon, .amazon])
        XCTAssertTrue(imports.queue.isEmpty)
    }

    func testGoingToTheBackgroundBeforeTheImportStartsKeepsItForNextTime() async {
        let imports = make()
        imports.foregrounded()
        // Signed in and to the background in one go: the import was scheduled but hadn't started.
        imports.signedIn(.amazon)
        imports.backgrounded()
        await settle()
        XCTAssertEqual(runner.started, [], "nothing started in the background")
        XCTAssertNil(imports.running)
        XCTAssertEqual(imports.queue.map(\.store), [.amazon])
        imports.foregrounded()
        await settle()
        XCTAssertEqual(runner.started, [.amazon])
        XCTAssertTrue(imports.queue.isEmpty)
    }

    func testNothingRunsInTheBackground() async {
        let imports = make()
        imports.foregrounded()
        await setUp(imports, .amazon)
        imports.backgrounded()
        runner.started = []
        await imports.importNow("amazon")
        await settle()
        XCTAssertTrue(runner.started.isEmpty)
        await imports.signIn(.carta)
        XCTAssertEqual(presenter.shown, [], "no sheet while the app isn't in front")
    }

    func testWhenAStoreIsDue() {
        let now = clock
        var record = StoreRecord()
        XCTAssertFalse(StoreImports.due(record, store: .amazon, cartaEvery: 1, now: now), "not set up")
        record.setUp = true
        XCTAssertTrue(StoreImports.due(record, store: .amazon, cartaEvery: 1, now: now), "never imported")
        record.lastSuccess = now - 21 * 3600
        XCTAssertTrue(StoreImports.due(record, store: .amazon, cartaEvery: 1, now: now))
        record.lastSuccess = now - 10 * 3600
        XCTAssertFalse(StoreImports.due(record, store: .amazon, cartaEvery: 1, now: now))
        record.lastSuccess = now - 3 * 86_400
        XCTAssertFalse(StoreImports.due(record, store: .carta, cartaEvery: 7, now: now), "Carta weekly")
        XCTAssertTrue(StoreImports.due(record, store: .carta, cartaEvery: 1, now: now))
        record.lastSuccess = now - 7 * 86_400 + 3600
        XCTAssertTrue(StoreImports.due(record, store: .carta, cartaEvery: 7, now: now), "a little under the week")
        XCTAssertFalse(StoreImports.due(record, store: .carta, cartaEvery: 30, now: now))
        record.lastAttempt = now - 1800
        XCTAssertFalse(StoreImports.due(record, store: .amazon, cartaEvery: 1, now: now), "failed half an hour ago")
        record.lastAttempt = nil
        record.needsSignIn = true
        XCTAssertFalse(StoreImports.due(record, store: .amazon, cartaEvery: 1, now: now), "waiting for a sign-in")
    }

    func testAStoreImportedElsewhereTodayIsNotDue() {
        var record = StoreRecord()
        record.setUp = true
        record.lastSuccess = clock - 3 * 86_400
        XCTAssertTrue(StoreImports.due(record, store: .amazon, cartaEvery: 1, now: clock))
        let counted = StoreImports.counting(clock - 3600, in: record)
        XCTAssertFalse(StoreImports.due(counted, store: .amazon, cartaEvery: 1, now: clock), "an import elsewhere took it an hour ago")
        XCTAssertEqual(StoreImports.counting(clock - 9 * 86_400, in: record).lastSuccess, record.lastSuccess, "the app's is later")
        XCTAssertEqual(StoreImports.counting(nil, in: record), record)
    }

    func testAStoreThatKeepsAskingStopsResumingByItself() async {
        let imports = make()
        imports.foregrounded()
        for _ in 0..<StoreImports.resumesPerHour { await setUp(imports, .carta) }
        XCTAssertEqual(runner.started.count, StoreImports.resumesPerHour)
        await setUp(imports, .carta)
        XCTAssertEqual(runner.started.count, StoreImports.resumesPerHour, "the next import is the person's to start")
        XCTAssertEqual(state(imports, .carta), .signedIn)
        clock += 3700
        await setUp(imports, .carta)
        XCTAssertEqual(runner.started.count, StoreImports.resumesPerHour + 1)
    }

    func testASignInPageThatDidNotLoadIsSaidOnTheCard() async {
        let imports = make()
        imports.signInClosed(.costco)
        XCTAssertNil(imports.status.stores[2].last, "closed after a page that loaded: nothing to say")
        imports.signInClosed(.costco, loadFailed: true)
        XCTAssertEqual(imports.status.stores[2].last, LastImport(ok: false, at: clock, message: StoreImports.signInPageFailed(.costco)))
        XCTAssertEqual(state(imports, .costco), .notSetUp)
        imports.signInClosed(.costco)
        XCTAssertNil(imports.status.stores[2].last, "a later sheet loaded fine: the old message goes")
    }

    func testSigningOutOfAStoreDeletesItsSignIn() async {
        let imports = make()
        imports.foregrounded()
        await setUp(imports, .amazon)
        await imports.signOut(.amazon)
        XCTAssertEqual(removed, [.amazon])
        XCTAssertEqual(runner.discarded, [.amazon])
        XCTAssertEqual(state(imports, .amazon), .notSetUp)
        XCTAssertNil(imports.status.stores[0].last)
    }

    func testADeletionWebKitRefusedIsFinishedBeforeTheStoreIsSignedInAgain() async {
        let imports = make()
        imports.foregrounded()
        await setUp(imports, .amazon)
        refusals = 2
        await imports.signOut(.amazon)
        XCTAssertEqual(imports.state.deleting, ["amazon"], "kept to try again")
        XCTAssertEqual(state(imports, .amazon), .notSetUp)
        // Still refused: no sheet on the old sign-in.
        await imports.signIn(.amazon)
        XCTAssertEqual(presenter.shown, [])
        XCTAssertEqual(imports.status.stores[0].last?.ok, false)
        // Through: the sheet opens on a clean store.
        await imports.signIn(.amazon)
        XCTAssertEqual(presenter.shown, [.amazon])
        XCTAssertEqual(removed, [.amazon, .amazon, .amazon])
        XCTAssertEqual(imports.state.deleting, [])
        XCTAssertNil(imports.status.stores[0].last, "the sign-out went through: nothing left to try again")
        // Kept across launches until done.
        refusals = 1
        presenter.showing = nil
        await imports.forgetAll()
        XCTAssertEqual(make().state.deleting?.count, 1)
        await make().finishDeletions()
        XCTAssertEqual(make().state.deleting, [])
    }

    func testStoresBelongToTheRunwayTheyWereSetUpFor() async {
        let imports = make()
        imports.foregrounded()
        await setUp(imports, .amazon)
        // Signed out and back in to the same Runway: kept.
        let checked1 = await imports.checkServer()
        XCTAssertTrue(checked1)
        XCTAssertEqual(removed, [])
        XCTAssertEqual(state(imports, .amazon), .signedIn)
        // Signed in to another: every store's sign-in goes.
        server.url = URL(string: "https://other.example.com")
        let checked2 = await imports.checkServer()
        XCTAssertTrue(checked2)
        XCTAssertEqual(Set(removed), Set(StoreID.allCases))
        XCTAssertEqual(state(imports, .amazon), .notSetUp)
        XCTAssertEqual(imports.state.server, "https://other.example.com:443")
        // No Runway signed in: nothing runs.
        server.url = nil
        let checked3 = await imports.checkServer()
        XCTAssertFalse(checked3)
    }

    func testTheStateIsKeptAcrossLaunches() async {
        let imports = make()
        imports.foregrounded()
        await setUp(imports, .target)
        imports.setCartaEvery(30)
        imports.setCartaEvery(5)
        let again = make()
        XCTAssertEqual(again.state.cartaEvery, 30)
        XCTAssertEqual(state(again, .target), .signedIn)
    }

    func testForgettingEverything() async throws {
        let imports = make()
        imports.foregrounded()
        await setUp(imports, .amazon)
        try imports.setValues(["targetApi": ["key": "k"]])
        await imports.forgetAll()
        XCTAssertEqual(Set(removed), Set(StoreID.allCases))
        XCTAssertEqual(imports.values(["targetApi"]).count, 0)
        XCTAssertEqual(state(imports, .amazon), .notSetUp)
    }

    func testOnlyTargetsValuesAreKept() throws {
        let imports = make()
        try imports.setValues(["targetApi": ["base": "https://api.target.com/x", "key": "k"]])
        XCTAssertEqual((imports.values(["targetApi"])["targetApi"] as? [String: String])?["key"], "k")
        XCTAssertThrowsError(try imports.setValues(["token": "x"]))
        XCTAssertThrowsError(try imports.setValues(["targetLearned": String(repeating: "x", count: StoreImports.valuesLimit + 1)]))
    }
}

// MARK: - The Stores card's bridge

@MainActor
final class StoresBridgeTests: XCTestCase {
    func testTheShellRegistersTheStoresBridge() {
        XCTAssertEqual(ShellViewController.bridges(PageLocation()).map(\.name), ["runwayStores", "runwayLocation"])
    }

    func testItAnswersWithTheStatus() async throws {
        let suite = "StoresBridgeTests.\(UUID().uuidString)"
        let defaults = UserDefaults(suiteName: suite)!
        defer { defaults.removePersistentDomain(forName: suite) }
        let imports = StoreImports(runner: FakeRunner(), presenter: FakePresenter(), defaults: defaults,
                                   currentServer: { URL(string: "https://runway.example.com") }, removeData: { _ in true })
        let bridge = StoresBridge(imports: imports)
        let answered = try await bridge.answer(["op": "status"])
        let reply = try XCTUnwrap(answered as? [String: Any])
        XCTAssertEqual(reply["cartaEvery"] as? Int, 1)
        let stores = try XCTUnwrap(reply["stores"] as? [[String: Any]])
        XCTAssertEqual(stores.map { $0["id"] as? String }, ["amazon", "target", "costco", "carta"])
        XCTAssertEqual(stores.map { $0["state"] as? String }, ["notSetUp", "notSetUp", "notSetUp", "notSetUp"])
        XCTAssertEqual(stores[0]["name"] as? String, "Amazon")
        let setAnswer = try await bridge.answer(["op": "setCartaEvery", "days": 7])
        let set = try XCTUnwrap(setAnswer as? [String: Any])
        XCTAssertEqual(set["cartaEvery"] as? Int, 7)
        for bad: [String: Any] in [["op": "signIn", "store": "walmart"], ["op": "import"], ["op": "setCartaEvery", "days": 3],
                                   ["op": "readCookies"], ["store": "amazon"]] {
            do {
                _ = try await bridge.answer(bad)
                XCTFail("answered \(bad)")
            } catch {}
        }
    }

    func testTheEventGoesOnlyToThePersonsOwnServer() {
        let server = URL(string: "https://runway.example.com")
        XCTAssertTrue(StoresEvent.shows(URL(string: "https://runway.example.com/settings"), server: server))
        XCTAssertFalse(StoresEvent.shows(URL(string: "https://www.amazon.com/"), server: server))
        XCTAssertFalse(StoresEvent.shows(URL(string: "http://runway.example.com/"), server: server))
        XCTAssertFalse(StoresEvent.shows(nil, server: server))
        XCTAssertFalse(StoresEvent.shows(URL(string: "https://runway.example.com/"), server: nil))
    }
}
